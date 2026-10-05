import type { ReviewComment } from "../../types/review.js";
import { REVIEW_SCHEMA } from "../schema.js";
import { parseReviewResponse } from "../parser.js";
import { callLlmAgent, type LlmMessage } from "../llmClient.js";
import { AGENT_TOOLS, executeAgentTool, type AgentToolContext } from "./agentTools.js";
import { verifyMissingErrorHandling } from "../astVerifier.js";

function filterValidComments(
  comments: ReviewComment[],
  targetFile: string,
  codeSnippet: string
): ReviewComment[] {
  return comments.filter((c) => {
    if (c.file !== targetFile) return false;
    if (c.category === "MISSING_ERROR_HANDLING") {
      const verification = verifyMissingErrorHandling(codeSnippet, c.message, c.line);
      if (!verification.valid) {
        console.log(
          `[CodeGate:${targetFile}] Discarding invalid error handling comment: "${c.message}". Reason: ${verification.reason}`
        );
        return false;
      }
    }
    return true;
  });
}

export interface AgentLoopOptions {
  maxTurns?: number;
  context: AgentToolContext;
  llmCaller?: typeof callLlmAgent; // Injected for unit testing / mocking
  signal?: AbortSignal;
}

import { SYSTEM_PROMPT } from "../prompts.js";

export const AGENT_SYSTEM_PROMPT = `${SYSTEM_PROMPT}

## Agent Investigation & Tool Usage:
1. When evaluating the diff, if you are unsure whether an operation is safe, what an imported helper throws, or where a function is called, USE YOUR TOOLS:
   - 'readFile': Read signatures or context in related files.
   - 'searchRepo': Find call-sites or declarations across the repository.
2. When you have sufficient evidence (or if the diff is self-contained), STOP calling tools and return your final evaluation.
3. Your final response must be valid JSON matching the schema. If the code is correct, return has_violations: false, comments: [].`;

/**
 * Executes an autonomous investigation loop for a single file diff chunk.
 */
export async function runAgentReviewLoop(
  file: string,
  cleanedDiff: string,
  options: AgentLoopOptions
): Promise<ReviewComment[]> {
  const maxTurns = options.maxTurns ?? 3;
  const caller = options.llmCaller ?? callLlmAgent;

  const messages: LlmMessage[] = [
    { role: "system", content: AGENT_SYSTEM_PROMPT },
    {
      role: "user",
      content: `File: ${file}\nCode:\n${cleanedDiff}\n\nInvestigate using tools if necessary, or return your review evaluation.`,
    },
  ];

  let currentTurn = 0;

  while (currentTurn < maxTurns) {
    if (options.signal?.aborted) {
      console.log(`[AgentLoop:${file}] Loop aborted by signal.`);
      return [];
    }

    currentTurn++;
    console.log(`[AgentLoop:${file}] Turn ${currentTurn}/${maxTurns}...`);

    const response = await caller(messages, {
      tools: AGENT_TOOLS,
      schema: {
        name: "review_response",
        schema: REVIEW_SCHEMA,
      },
      signal: options.signal,
    });

    if (options.signal?.aborted) return [];

    // 1. Tool Call Turn
    if (response.toolCalls && response.toolCalls.length > 0) {
      console.log(`[AgentLoop:${file}] Agent requested ${response.toolCalls.length} tool call(s): ${response.toolCalls.map(t => t.name).join(", ")}`);

      // Check if the agent submitted its final review via submitReview or json tool
      const submitCall = response.toolCalls.find((tc) => tc.name === "submitReview" || tc.name === "json");
      if (submitCall) {
        console.log(`[AgentLoop:${file}] Agent successfully submitted review via submitReview at turn ${currentTurn}.`);
        const rawComments = Array.isArray(submitCall.args?.comments) ? submitCall.args.comments : [];
        const validatedComments: ReviewComment[] = rawComments.map((c: any) => ({
          file: c.file || file,
          line: typeof c.line === "number" ? c.line : undefined,
          category: c.category || "MISSING_ERROR_HANDLING",
          message: c.message || "",
          suggestion: c.suggestion || "",
        }));
        return filterValidComments(validatedComments, file, cleanedDiff);
      }

      // Append assistant's intent to call tools
      messages.push({
        role: "assistant",
        content: response.content || null,
        tool_calls: response.toolCalls.map((tc) => ({
          id: tc.id,
          type: "function",
          function: {
            name: tc.name,
            arguments: JSON.stringify(tc.args),
          },
        })),
      });

      // Execute each tool and append the observation
      for (const call of response.toolCalls) {
        const observation = await executeAgentTool(call.name, call.args, options.context);
        messages.push({
          role: "tool",
          tool_call_id: call.id,
          content: observation,
        });
      }

      // Continue to next turn with observations in history
      continue;
    }

    // 2. Final Verdict Phase (No tools called)
    if (response.content || !response.toolCalls || response.toolCalls.length === 0) {
      console.log(`[AgentLoop:${file}] Investigation concluded at turn ${currentTurn}. Enforcing REVIEW_SCHEMA verdict...`);
      messages.push({
        role: "assistant",
        content: response.content || "Investigation complete.",
      });
      messages.push({
        role: "user",
        content: "Now emit your final review evaluation strictly conforming to the JSON schema. Identify any unhandled exceptions, missing error handling, or security risks in the diff.",
      });

      const finalStructuredResponse = await caller(messages, {
        schema: {
          name: "review_response",
          schema: REVIEW_SCHEMA,
        },
        signal: options.signal,
      });

      if (options.signal?.aborted) return [];

      const parsed = parseReviewResponse(finalStructuredResponse.content);
      return filterValidComments(parsed, file, cleanedDiff);
    }

    break;
  }

  // Fallback if max turns reached without final response
  if (options.signal?.aborted) return [];
  console.log(`[AgentLoop:${file}] Reached max turns without final output. Forcing conclusion...`);
  messages.push({
    role: "user",
    content: "Please provide your final JSON review comments now based on the findings.",
  });

  const finalResponse = await caller(messages, {
    schema: {
      name: "review_response",
      schema: REVIEW_SCHEMA,
    },
    signal: options.signal,
  });

  if (options.signal?.aborted) return [];
  const finalComments = parseReviewResponse(finalResponse.content);
  return filterValidComments(finalComments, file, cleanedDiff);
}
