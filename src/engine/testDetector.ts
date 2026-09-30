import fs from "node:fs";
import path from "node:path";
import { cleanDiffForModel, type FileDiffChunk } from "./diffCleaner.js";
import type { ReviewComment } from "../types/review.js";
import {
  TEST_VERIFICATION_PROMPT,
  TEST_VERIFICATION_SCHEMA,
  TEST_COVERAGE_PROMPT,
  TEST_COVERAGE_SCHEMA,
} from "./testPrompts.js";
import { callLlm } from "./llmClient.js";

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

  // Primary feature stem (e.g. "notes.repository" -> "notes")
  const stem = baseName.split(".")[0] || baseName;
  const pascalStem = stem.charAt(0).toUpperCase() + stem.slice(1);

  // Strip leading "src/" or "./src/" for mirrored tests directory structures
  const relativeSubdir = dirName.replace(/^(\.\/)?src\/?/, "");

  const candidates = new Set<string>();

  // Standard test roots
  const testRoots = ["tests", "tests/unit", "tests/integration", "tests/e2e"];
  if (relativeSubdir) {
    testRoots.push(`tests/${relativeSubdir}`);
    testRoots.push(`tests/unit/${relativeSubdir}`);
    testRoots.push(`tests/integration/${relativeSubdir}`);
  }

  // Common architectural layer suffixes for multi-layer/integration tests
  const layerSuffixes = ["", ".routes", ".controller", ".service", ".repository", ".api", ".handler"];

  for (const root of testRoots) {
    // 1. tests/test<PascalCase>.ts (used in this project)
    candidates.add(`${root}/test${baseWithoutTest}${ext}`);
    candidates.add(`${root}/test${pascalName}${ext}`);
    candidates.add(`${root}/test${pascalStem}${ext}`);

    // 2. tests/<name>.test.ts & spec.ts
    candidates.add(`${root}/${baseName}${ext}`);
    candidates.add(`${root}/${baseName}.test${ext}`);
    candidates.add(`${root}/${baseName}.spec${ext}`);

    // 3. Multi-layer & feature stem matching (e.g., tests/unit/notes.routes.test.ts)
    for (const layer of layerSuffixes) {
      candidates.add(`${root}/${stem}${layer}.test${ext}`);
      candidates.add(`${root}/${stem}${layer}.spec${ext}`);
    }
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

  const content = await callLlm(
    [
      { role: "system", content: TEST_VERIFICATION_PROMPT },
      { role: "user", content: `Evaluate this code diff:\n${cleanedDiff}` },
    ],
    {
      schema: {
        name: "test_verification",
        schema: TEST_VERIFICATION_SCHEMA,
      },
    }
  );

  if (!content) {
    return { needsTest: false, reason: "Model evaluation skipped or returned empty." };
  }

  try {
    const parsed = JSON.parse(content);
    return {
      needsTest: Boolean(parsed.needs_test),
      reason: parsed.reason || "Behavioral code changes detected without test updates.",
    };
  } catch (error) {
    return { needsTest: false, reason: "Failed to parse model evaluation response." };
  }
}

export function extractTestTitlesFromDiff(rawDiff: string): string[] {
  const titles: string[] = [];
  const regex = /(?:it|test|describe)(?:\.only|\.skip)?\s*\(\s*['"`]([^'"`]+)['"`]/g;
  const nonDeletedLines = rawDiff
    .split("\n")
    .filter((line) => !line.startsWith("-"))
    .join("\n");
  let match: RegExpExecArray | null;

  while ((match = regex.exec(nonDeletedLines)) !== null) {
    if (match[1]) {
      titles.push(match[1]);
    }
  }

  return Array.from(new Set(titles));
}

async function verifyTestCoversDiff(
  codeDiff: string,
  testDiff: string
): Promise<{ coversChanges: boolean; reason: string }> {
  const cleanedCode = cleanDiffForModel(codeDiff);
  const titles = extractTestTitlesFromDiff(testDiff);

  let testRepresentation: string;
  if (titles.length > 0) {
    testRepresentation = `Updated/Added Test Cases:\n${titles.map((t) => `- ${t}`).join("\n")}`;
  } else {
    testRepresentation = `Test Diff:\n${cleanDiffForModel(testDiff)}`;
  }

  const promptContent = `### CODE DIFF TO EVALUATE:\n${cleanedCode}\n\n### TEST COVERAGE:\n${testRepresentation}`;

  const content = await callLlm(
    [
      { role: "system", content: TEST_COVERAGE_PROMPT },
      { role: "user", content: promptContent },
    ],
    {
      schema: {
        name: "test_coverage",
        schema: TEST_COVERAGE_SCHEMA,
      },
    }
  );

  if (!content) {
    return { coversChanges: true, reason: "Model evaluation skipped or returned empty." };
  }

  try {
    const parsed = JSON.parse(content);
    return {
      coversChanges: Boolean(parsed.covers_changes),
      reason: parsed.reason || "Test coverage evaluation completed.",
    };
  } catch (error) {
    return { coversChanges: true, reason: "Failed to parse test coverage evaluation." };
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
    const ext = path.extname(chunk.file);
    const baseName = path.basename(chunk.file, ext);
    const stem = baseName.split(".")[0] || baseName;
    const pascalStem = stem.charAt(0).toUpperCase() + stem.slice(1);

    const touchedTest = Array.from(touchedFiles).find((file) => {
      const isTest = /(^|\/)(tests?|__tests__)\//i.test(file) || /\.(test|spec)\.[jt]sx?$/i.test(file);
      if (!isTest) return false;
      const testBase = path.basename(file);
      return (
        candidateTestPaths.includes(file) ||
        testBase.startsWith(`${stem}.`) ||
        testBase.startsWith(`${stem}_`) ||
        testBase.startsWith(`test${stem}`) ||
        testBase.startsWith(`test${pascalStem}`)
      );
    });

    const firstLine = getFirstChangedLine(chunk.rawDiff);

    if (touchedTest) {
      // 1. Did the code diff actually change behavior?
      const isBehavioral = await verifyDiffNeedsTest(chunk.rawDiff);
      if (!isBehavioral.needsTest) {
        // Purely cosmetic change, passes clean
        continue;
      }

      // 2. Behavioral code change: verify touched test diff actually covers the change
      const testChunk = chunks.find((c) => c.file === touchedTest);
      if (testChunk) {
        const coverage = await verifyTestCoversDiff(chunk.rawDiff, testChunk.rawDiff);
        if (!coverage.coversChanges) {
          comments.push({
            file: chunk.file,
            line: firstLine,
            category: "MISSING_TEST",
            message: `Changes in \`${chunk.file}\` are not covered by modified tests in \`${touchedTest}\`. ${coverage.reason}`,
            suggestion: `Add or update test cases in \`${touchedTest}\` to cover these changes.`,
          });
        }
      }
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
