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
import { hashDiff, getCachedReview, setCachedReview } from "./reviewCache.js";


export interface ReviewOptions extends TestDetectorOptions {
  getRepoFiles?: () => Promise<Set<string>>;
  getFileContent?: (path: string) => Promise<string | null>;
  maxContextFiles?: number;
  cacheKeyPrefix?: string;
}

export async function reviewDiff(diff: string, options?: ReviewOptions): Promise<ReviewComment[]> {
  const trimmedDiff = diff.trim();
  if (!trimmedDiff) {
    console.log("[Reviewer] Received empty diff. Skipping review.");
    return [];
  }

  // 1. Split multi-file diff into individual file chunks
  const chunks = splitDiffIntoFiles(trimmedDiff);
  const activeChunks = chunks.filter((c) => !isIgnoredFile(c.file));
  console.log(`[Reviewer] Parsed ${chunks.length} file chunk(s). Active (non-ignored): ${activeChunks.length}`);

  if (activeChunks.length === 0) {
    console.log("[Reviewer] No active files to review after filtering ignored patterns.");
    return [];
  }

  // 2. FAIL-FAST GATE: Run Gitleaks on each file chunk (exact file & line precision)
  console.log(`[Reviewer:Gate 1] Running Gitleaks on ${activeChunks.length} active chunk(s)...`);
  const allLeaks: ReviewComment[] = [];
  for (const chunk of activeChunks) {
    const leaks = await runGitleaks(chunk.rawDiff, chunk.file);
    if (leaks.length > 0) {
      allLeaks.push(...leaks);
    }
  }
  console.log(`[Reviewer:Gate 1] Gitleaks scan complete. Leaks detected: ${allLeaks.length}`);

  // 3. FAIL-FAST GATE: Detect hardcoded SSRF / Private IPs (<1ms in-memory)
  console.log("[Reviewer:Gate 2] Running SSRF and private IP detection...");
  const ssrfComments = detectSsrfAndPrivateIps(activeChunks);
  console.log(`[Reviewer:Gate 2] SSRF check complete. Issues detected: ${ssrfComments.length}`);

  // Pre-fetch repo files for test routing and context enrichment
  let repoFiles: Set<string> | null = null;
  let repoTestFiles: string[] | undefined = options?.repoTestFiles;

  if (options?.getRepoFiles) {
    try {
      console.log("[Reviewer] Fetching repository file index for test and context resolution...");
      repoFiles = await options.getRepoFiles();
      if (!repoTestFiles && repoFiles) {
        repoTestFiles = Array.from(repoFiles).filter((f) =>
          /(^|\/)(tests?|__tests__)\//i.test(f) || /\.(test|spec)\.[jt]sx?$/i.test(f)
        );
      }
      console.log(`[Reviewer] Discovered ${repoTestFiles?.length ?? 0} existing test file(s) in repository.`);
    } catch (err: any) {
      console.error("[Reviewer] Failed to fetch repo files:", err.message);
    }
  }

  // 4. MISSING TEST GATE: Check for missing test files or untested logic changes
  console.log("[Reviewer:Gate 3] Checking test coverage requirements...");
  const missingTestComments = await detectMissingTests(activeChunks, {
    ...options,
    repoTestFiles,
  });
  console.log(`[Reviewer:Gate 3] Test coverage check complete. Missing test issues: ${missingTestComments.length}`);

  // 5. AI REVIEW GATE: Review each code file individually with clean context
  const allComments: ReviewComment[] = [];
  const maxContextFiles = options?.maxContextFiles ?? 5;
  const logicChunks = activeChunks.filter((c) => isLogicFile(c.file));
  console.log(`[Reviewer:Gate 4] Evaluating ${logicChunks.length} executable logic file(s) with LLM...`);

  for (const chunk of activeChunks) {
    // Only review executable logic files for runtime safety (skip tests, types, configs, schemas)
    if (!isLogicFile(chunk.file)) {
      continue;
    }

    const cleanedDiff = cleanDiffForModel(chunk.rawDiff);
    // Skip files that have no code changes after cleaning (e.g. only deleted lines or comments)
    if (!cleanedDiff || cleanedDiff.endsWith("Code:")) {
      console.log(`[Reviewer:Gate 4] Skipping ${chunk.file}: No effective code additions.`);
      continue;
    }

    const cacheKey = options?.cacheKeyPrefix ? `${options.cacheKeyPrefix}:${chunk.file}` : null;
    const diffHash = hashDiff(chunk.rawDiff);

    if (cacheKey) {
      const cached = getCachedReview(cacheKey, diffHash);
      if (cached) {
        console.log(`[Reviewer:Gate 4] Cache hit for ${chunk.file}. Reusing ${cached.length} comments.`);
        allComments.push(...cached);
        continue;
      }
    }

    let userPrompt = cleanedDiff;

    // Context enrichment: resolve and fetch imported local dependencies
    if (options?.getRepoFiles && options?.getFileContent) {
      if (!repoFiles) {
        try {
          repoFiles = await options.getRepoFiles();
        } catch (err: any) {
          console.error("[Reviewer:Gate 4] Failed to fetch repo files for context enrichment:", err.message);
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
          console.log(`[Reviewer:Gate 4] Enriched ${chunk.file} with ${resolvedSnippets.length} reference file(s).`);
          userPrompt = `### REFERENCED CONTEXT FILES (READ-ONLY REFERENCE ONLY):\n${resolvedSnippets.join("\n\n")}\n\n### PULL REQUEST DIFF TO REVIEW:\n${cleanedDiff}`;
        }
      }
    }

    console.log(`[Reviewer:Gate 4] Calling LLM review on: ${chunk.file}...`);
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
      console.warn(`[Reviewer:Gate 4] Empty response from LLM for ${chunk.file}.`);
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
    console.log(`[Reviewer:Gate 4] ${chunk.file} review complete. Valid comments: ${validComments.length}`);

    if (cacheKey) {
      setCachedReview(cacheKey, diffHash, validComments);
    }
    allComments.push(...validComments);
  }

  const totalResults = [...allLeaks, ...ssrfComments, ...missingTestComments, ...allComments];
  console.log(`[Reviewer] Finished pipeline. Total issues across all gates: ${totalResults.length}`);
  return totalResults;
}