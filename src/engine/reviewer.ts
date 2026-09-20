import { SYSTEM_PROMPT } from "./prompts.js";
import { parseReviewResponse } from "./parser.js";
import type { ReviewComment } from "../types/review.js";
import { REVIEW_SCHEMA } from "./schema.js";
import { runGitleaks } from "./gitleaks.js";
import { cleanDiffForModel } from "./diffCleaner.js";

export async function reviewDiff(diff: string): Promise<ReviewComment[]> {
  const trimmedDiff = diff.trim();

  // 1. FAIL-FAST GATE: Run Gitleaks (25ms in-memory scan for secrets)
  const leakComments = await runGitleaks(trimmedDiff);
  if (leakComments.length > 0) {
    // Critical security breach detected: short-circuit immediately!
    return leakComments;
  }

  // 2. Preprocess diff into clean, human-readable code for the AI model
  const cleanedDiff = cleanDiffForModel(trimmedDiff);

  // 3. AI REVIEW GATE: Invoke model for semantic logic & reliability review
  const response = await fetch("http://localhost:11434/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      model: "qwen2.5-coder:3b",
      messages: [
        { role: "system", content: SYSTEM_PROMPT },
        { role: "user", content: cleanedDiff }
      ],
      format: REVIEW_SCHEMA,
      options: {
        temperature: 0
      },
      stream: false
    })
  });

  if (!response.ok) {
    console.error(`Error: Received status ${response.status} from reviewDiff API`);
    throw new Error(`Ollama API error: ${response.status} ${response.statusText}`);
  }

  const data = await response.json();
  const llmComments = parseReviewResponse(data.message?.content || "");
  return llmComments;
}