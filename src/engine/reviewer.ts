import { SYSTEM_PROMPT } from "./prompts.js";
import { parseReviewResponse } from "./parser.js";
import type { ReviewComment } from "../types/review.js";
import { REVIEW_SCHEMA } from "./schema.js";
import { runGitleaks } from "./gitleaks.js";
import { cleanDiffForModel, splitDiffIntoFiles, isIgnoredFile } from "./diffCleaner.js";

export async function reviewDiff(diff: string): Promise<ReviewComment[]> {
  const trimmedDiff = diff.trim();
  if (!trimmedDiff) {
    return [];
  }

  // 1. Split multi-file diff into individual file chunks
  const chunks = splitDiffIntoFiles(trimmedDiff);
  const activeChunks = chunks.filter((c) => !isIgnoredFile(c.file));

  if (activeChunks.length === 0) {
    return [];
  }

  // 2. FAIL-FAST GATE: Run Gitleaks on each file chunk (exact file & line precision)
  const allLeaks: ReviewComment[] = [];
  for (const chunk of activeChunks) {
    const leaks = await runGitleaks(chunk.rawDiff, chunk.file);
    if (leaks.length > 0) {
      allLeaks.push(...leaks);
    }
  }

  if (allLeaks.length > 0) {
    // Secret leak found: short-circuit immediately to save 100% of LLM calls
    return allLeaks;
  }

  // 3. AI REVIEW GATE: Review each code file individually with clean context
  const allComments: ReviewComment[] = [];

  for (const chunk of activeChunks) {
    const cleanedDiff = cleanDiffForModel(chunk.rawDiff);
    // Skip files that have no code changes after cleaning (e.g. only deleted lines or comments)
    if (!cleanedDiff || cleanedDiff.endsWith("Code:")) {
      continue;
    }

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
      console.error(`Error: Received status ${response.status} from Ollama for ${chunk.file}`);
      continue;
    }

    const data = await response.json();
    const comments = parseReviewResponse(data.message?.content || "");
    // Ensure file name is accurate
    for (const c of comments) {
      if (!c.file || c.file === "unknown") {
        c.file = chunk.file;
      }
    }
    allComments.push(...comments);
  }

  return allComments;
}