import { SYSTEM_PROMPT } from "./prompts.js";
import { parseReviewResponse } from "./parser.js";
import type { ReviewComment } from "../types/review.js";
import { REVIEW_SCHEMA } from "./schema.js";
import { runGitleaks } from "./gitleaks.js";
import { cleanDiffForModel, splitDiffIntoFiles, isIgnoredFile } from "./diffCleaner.js";
import { detectMissingTests, isLogicFile, type TestDetectorOptions } from "./testDetector.js";
import {
  extractLocalImportsWithSymbols,
  resolveImportToFile,
  sliceContextSnippet,
} from "./contextResolver.js";
import { detectSsrfAndPrivateIps } from "./ipDetector.js";
import { callLlm } from "./llmClient.js";


export interface ReviewOptions extends TestDetectorOptions {
  getRepoFiles?: () => Promise<Set<string>>;
  getFileContent?: (path: string) => Promise<string | null>;
  maxContextFiles?: number;
}

export async function reviewDiff(diff: string, options?: ReviewOptions): Promise<ReviewComment[]> {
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

  // 3. FAIL-FAST GATE: Detect hardcoded SSRF / Private IPs (<1ms in-memory)
  const ssrfComments = detectSsrfAndPrivateIps(activeChunks);

  // Pre-fetch repo files for test routing and context enrichment
  let repoFiles: Set<string> | null = null;
  let repoTestFiles: string[] | undefined = options?.repoTestFiles;

  if (options?.getRepoFiles) {
    try {
      repoFiles = await options.getRepoFiles();
      if (!repoTestFiles && repoFiles) {
        repoTestFiles = Array.from(repoFiles).filter((f) =>
          /(^|\/)(tests?|__tests__)\//i.test(f) || /\.(test|spec)\.[jt]sx?$/i.test(f)
        );
      }
    } catch (err: any) {
      console.error("Failed to fetch repo files:", err.message);
    }
  }

  // 4. MISSING TEST GATE: Check for missing test files or untested logic changes
  const missingTestComments = await detectMissingTests(activeChunks, {
    ...options,
    repoTestFiles,
  });

  // 5. AI REVIEW GATE: Review each code file individually with clean context
  const allComments: ReviewComment[] = [];
  const maxContextFiles = options?.maxContextFiles ?? 5;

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

    let userPrompt = cleanedDiff;

    // Context enrichment: resolve and fetch imported local dependencies
    if (options?.getRepoFiles && options?.getFileContent) {
      if (!repoFiles) {
        try {
          repoFiles = await options.getRepoFiles();
        } catch (err: any) {
          console.error("Failed to fetch repo files for context enrichment:", err.message);
        }
      }

      if (repoFiles && repoFiles.size > 0) {
        const importRefs = extractLocalImportsWithSymbols(chunk.rawDiff);
        const resolvedSnippets: string[] = [];
        const seenPaths = new Set<string>();

        for (const ref of importRefs) {
          if (resolvedSnippets.length >= maxContextFiles) break;
          const targetPath = resolveImportToFile(chunk.file, ref.path, repoFiles);
          if (!targetPath || seenPaths.has(targetPath)) continue;
          seenPaths.add(targetPath);

          const content = await options.getFileContent(targetPath);
          if (content) {
            const snippet = sliceContextSnippet(content, ref.symbols, 150);
            resolvedSnippets.push(`File: ${targetPath}\n\`\`\`\n${snippet}\n\`\`\``);
          }
        }

        if (resolvedSnippets.length > 0) {
          userPrompt = `### REFERENCED CONTEXT FILES (READ-ONLY REFERENCE ONLY):\n${resolvedSnippets.join("\n\n")}\n\n### PULL REQUEST DIFF TO REVIEW:\n${cleanedDiff}`;
        }
      }
    }

    const content = await callLlm(
      [
        { role: "system", content: SYSTEM_PROMPT },
        { role: "user", content: userPrompt }
      ],
      {
        schema: {
          name: "review_response",
          schema: REVIEW_SCHEMA
        }
      }
    );

    if (!content) {
      continue;
    }

    const comments = parseReviewResponse(content);
    // Ensure file name is accurate
    for (const c of comments) {
      if (!c.file || c.file === "unknown") {
        c.file = chunk.file;
      }
    }
    // Code Gate: Discard any comments on non-diff files (defense in depth)
    const validComments = comments.filter((c) => c.file === chunk.file);
    allComments.push(...validComments);

  }

  return [...allLeaks, ...ssrfComments, ...missingTestComments, ...allComments];
}