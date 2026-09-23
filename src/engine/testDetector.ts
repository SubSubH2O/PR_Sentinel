import fs from "node:fs";
import path from "node:path";
import { cleanDiffForModel, type FileDiffChunk } from "./diffCleaner.js";
import type { ReviewComment } from "../types/review.js";
import { TEST_VERIFICATION_PROMPT, TEST_VERIFICATION_SCHEMA } from "./testPrompts.js";

/**
 * Checks whether a file is a source logic file that should be tested.
 * Ignores declaration files, configs, test suites, and mocks.
 */
export function isLogicFile(filePath: string): boolean {
  const normalized = filePath.replace(/\\/g, "/");
  const isCode = /\.(ts|js|tsx|jsx)$/.test(normalized);
  const isIgnored =
    /\.(d\.ts|config\.[jt]s|json|md)$/.test(normalized) ||
    /(^|\/)(tests?|__tests__|mocks?|types?|interfaces?)\//i.test(normalized) ||
    /\.(test|spec|types?)\.[jt]sx?$/i.test(normalized) ||
    /(prompts?|schemas?)\.[jt]sx?$/i.test(normalized) ||
    /(^|\/)(server|index|main|app)\.[jt]sx?$/i.test(normalized);

  return isCode && !isIgnored;
}

/**
 * Returns common candidate test paths for a given source logic file.
 * Example for "src/engine/reviewer.ts":
 * - tests/testReviewer.ts
 * - tests/reviewer.test.ts
 * - tests/engine/reviewer.test.ts
 * - src/engine/reviewer.test.ts
 * - src/engine/reviewer.spec.ts
 */
export function getCandidateTestPaths(filePath: string): string[] {
  const normalized = filePath.replace(/\\/g, "/");
  const ext = path.extname(normalized);
  const baseName = path.basename(normalized, ext);
  const dirName = path.dirname(normalized);

  // Capitalize first letter for "testReviewer.ts" convention
  const pascalName = baseName.charAt(0).toUpperCase() + baseName.slice(1);

  // If baseName already starts with "test" (e.g. "testDetector"), don't duplicate to "testTestDetector"
  const cleanBase = baseName.replace(/^test/i, "");
  const baseWithoutTest = cleanBase ? cleanBase.charAt(0).toUpperCase() + cleanBase.slice(1) : baseName;

  // Strip leading "src/" or "./src/" for mirrored tests directory structures
  const relativeSubdir = dirName.replace(/^(\.\/)?src\/?/, "");

  const candidates = new Set<string>();

  // 1. tests/test<PascalCase>.ts (used in this project, e.g. tests/testReviewer.ts, tests/testDetector.ts)
  candidates.add(`tests/test${baseWithoutTest}${ext}`);
  candidates.add(`tests/test${pascalName}${ext}`);
  candidates.add(`tests/${baseName}${ext}`);

  // 2. tests/<name>.test.ts
  candidates.add(`tests/${baseName}.test${ext}`);

  // 3. tests/<subdir>/<name>.test.ts
  if (relativeSubdir) {
    candidates.add(`tests/${relativeSubdir}/${baseName}.test${ext}`);
    candidates.add(`tests/${relativeSubdir}/test${baseWithoutTest}${ext}`);
    candidates.add(`tests/${relativeSubdir}/test${pascalName}${ext}`);
  }

  // 4. Colocated: <dir>/<name>.test.ts & <dir>/<name>.spec.ts
  candidates.add(`${dirName}/${baseName}.test${ext}`);
  candidates.add(`${dirName}/${baseName}.spec${ext}`);

  return Array.from(candidates);
}

function getFirstChangedLine(diff: string): number | undefined {
  const match = diff.match(/^@@ -\d+(?:,\d+)? \+(\d+)/m);
  return match?.[1] ? parseInt(match[1], 10) : undefined;
}

async function verifyDiffNeedsTest(
  rawDiff: string
): Promise<{ needsTest: boolean; reason: string }> {
  const cleanedDiff = cleanDiffForModel(rawDiff);
  const codeSection = cleanedDiff.split("Code:")[1]?.trim() || "";
  if (!codeSection) {
    return { needsTest: false, reason: "No executable code changes detected." };
  }

  try {
    const response = await fetch("http://localhost:11434/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        model: "qwen2.5-coder:3b",
        messages: [
          { role: "system", content: TEST_VERIFICATION_PROMPT },
          { role: "user", content: `Evaluate this code diff:\n${cleanedDiff}` },
        ],
        format: TEST_VERIFICATION_SCHEMA,
        options: { temperature: 0 },
        stream: false,
      }),
    });

    if (!response.ok) {
      return { needsTest: false, reason: "Ollama evaluation skipped due to API error" };
    }

    const data = await response.json();
    const content = data.message?.content;
    if (!content) {
      return { needsTest: false, reason: "Empty response from Ollama" };
    }

    const parsed = JSON.parse(content);
    return {
      needsTest: Boolean(parsed.needs_test),
      reason: parsed.reason || "Behavioral code changes detected without test updates.",
    };
  } catch (error) {
    console.error("Failed to verify diff with Ollama:", error);
    return { needsTest: false, reason: "Error calling model" };
  }
}

export interface TestDetectorOptions {
  checkFileExists?: (filePath: string) => Promise<boolean>;
}

/**
 * Scans PR diff chunks for missing unit tests or untested logic modifications.
 */
export async function detectMissingTests(
  chunks: FileDiffChunk[],
  options?: TestDetectorOptions
): Promise<ReviewComment[]> {
  const fileChecker = options?.checkFileExists ?? (async (p: string) => fs.existsSync(p));
  const comments: ReviewComment[] = [];

  // Set of all files touched in this PR diff
  const touchedFiles = new Set(chunks.map((c) => c.file));

  for (const chunk of chunks) {
    if (!isLogicFile(chunk.file)) {
      continue;
    }

    const candidateTestPaths = getCandidateTestPaths(chunk.file);

    // 1. Did the PR modify or add a test file for this logic file?
    const touchedTest = candidateTestPaths.find((p) => touchedFiles.has(p));
    if (touchedTest) {
      continue;
    }

    // 2. If not touched in PR, does a test file already exist in the repository?
    let existingTestPath: string | null = null;
    for (const candidate of candidateTestPaths) {
      if (await fileChecker(candidate)) {
        existingTestPath = candidate;
        break;
      }
    }

    const firstLine = getFirstChangedLine(chunk.rawDiff);

    // Case A: No test file exists anywhere (neither in PR nor in repo)
    if (!existingTestPath) {
      const suggestedPath = candidateTestPaths[0] ?? `tests/test${path.basename(chunk.file)}`;
      comments.push({
        file: chunk.file,
        line: firstLine,
        category: "MISSING_TEST",
        message: `No test file found for \`${chunk.file}\`. Logic files should have corresponding unit tests.`,
        suggestion: `Create a unit test file at \`${suggestedPath}\`.`,
      });
      continue;
    }

    // Case B: Test file exists in repo, but was untouched in this PR diff.
    // Use Ollama to verify if this change altered behavior/logic vs cosmetic.
    const isBehavioral = await verifyDiffNeedsTest(chunk.rawDiff);
    if (isBehavioral.needsTest) {
      comments.push({
        file: chunk.file,
        line: firstLine,
        category: "MISSING_TEST",
        message: `Logic in \`${chunk.file}\` was modified without updating corresponding tests (\`${existingTestPath}\`). ${isBehavioral.reason}`,
        suggestion: `Add or update test cases in \`${existingTestPath}\` to cover these changes.`,
      });
    }
  }

  return comments;
}
