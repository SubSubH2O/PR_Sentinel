import { SYSTEM_PROMPT } from "./prompts.js";
import { parseReviewResponse } from "./parser.js";
import type { ReviewComment } from "../types/review.js";
import { REVIEW_SCHEMA } from "./schema.js";
import { runGitleaks } from "./gitleaks.js";
import { cleanDiffForModel, splitDiffIntoFiles, isIgnoredFile } from "./diffCleaner.js";
import { detectMissingTests, isLogicFile, type TestDetectorOptions } from "./testDetector.js";

export async function reviewDiff(diff: string, options?: TestDetectorOptions): Promise<ReviewComment[]> {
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

  // 3. MISSING TEST GATE: Check for missing test files or untested logic changes
  const missingTestComments = await detectMissingTests(activeChunks, options);

  // 4. AI REVIEW GATE: Review each code file individually with clean context
  const allComments: ReviewComment[] = [];

  for (const chunk of activeChunks) {
    // Only review executable logic files for runtime safety (skip tests, types, configs, schemas)
    if (!isLogicFile(chunk.file)) {
      continue;
    }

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

  return [...allLeaks, ...missingTestComments, ...allComments];
}