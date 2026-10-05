import fs from "node:fs";
import path from "node:path";
import { cleanDiffForModel, type FileDiffChunk } from "./diffCleaner.js";
import type { ReviewComment } from "../types/review.js";
import {
  TEST_VERIFICATION_PROMPT,
  TEST_VERIFICATION_SCHEMA,
  TEST_COVERAGE_PROMPT,
  TEST_COVERAGE_SCHEMA,
  FILE_ROUTER_PROMPT,
  FILE_ROUTER_SCHEMA,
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
    /(^|\/)(tests?|__tests__|mocks?|types?|interfaces?|scripts?)\//i.test(normalized) ||
    /\.(test|spec|types?)\.[jt]sx?$/i.test(normalized) ||
    /(prompts?|schemas?)\.[jt]sx?$/i.test(normalized) ||
    /(^|\/)(server|index|main|app|migrate|seed|seeds|pool|migrations?)(\.[a-zA-Z0-9]+)?$/i.test(normalized);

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

  // Common architectural layer suffixes and abbreviations
  const layerSuffixes = ["", ".routes", ".controller", ".service", ".repository", ".api", ".handler"];
  const layerAbbreviations = ["Repo", "Repository", "Service", "Controller", "Routes", "Api"];

  for (const root of testRoots) {
    // 1. tests/test<PascalCase>.ts (used in this project)
    candidates.add(`${root}/test${baseWithoutTest}${ext}`);
    candidates.add(`${root}/test${pascalName}${ext}`);
    candidates.add(`${root}/test${pascalStem}${ext}`);

    // Layer variations: testReflectionsRepo.ts, testUserSvc.ts
    for (const abbr of layerAbbreviations) {
      candidates.add(`${root}/test${pascalStem}${abbr}${ext}`);
      candidates.add(`${root}/${stem}.${abbr.toLowerCase()}.test${ext}`);
    }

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
  const lines = rawDiff
    .split("\n")
    .filter((line) => !line.startsWith("-"))
    .map((line) => (line.startsWith("+") ? line.slice(1) : line).trim());

  const stdRegex = /(?:it|test|describe)(?:\.only|\.skip)?\s*\(\s*['"`]([^'"`]+)['"`]/;
  const logRegex = /console\.(?:log|info)\s*\(\s*['"`](.*?(?:test|case).*?)['"`]/i;
  const commentRegex = /^\/\/\s*(?:(\d+[\.:\)]\s+test.*|case\s+[a-zA-Z0-9]+[:\.]?.*|test(?:ing|s)?\b.*))/i;

  for (const line of lines) {
    const stdMatch = line.match(stdRegex);
    if (stdMatch?.[1]) {
      titles.push(stdMatch[1].trim());
      continue;
    }

    const logMatch = line.match(logRegex);
    if (logMatch?.[1]) {
      titles.push(logMatch[1].replace(/[✔\(\)]/g, "").trim());
      continue;
    }

    const commentMatch = line.match(commentRegex);
    if (commentMatch?.[1]) {
      titles.push(commentMatch[1].trim());
      continue;
    }
  }

  return Array.from(new Set(titles.filter(Boolean)));
}

async function verifyTestCoversDiff(
  codeDiff: string,
  testDiff: string
): Promise<{ coversChanges: boolean; reason: string }> {
  const cleanedCode = cleanDiffForModel(codeDiff);
  const titles = extractTestTitlesFromDiff(testDiff);
  const cleanedTest = cleanDiffForModel(testDiff);

  let testRepresentation = `Test Diff:\n${cleanedTest}`;
  if (titles.length > 0) {
    testRepresentation = `Updated/Added Test Cases:\n${titles.map((t) => `- ${t}`).join("\n")}\n\n${testRepresentation}`;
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

export interface FileClassificationResult {
  ignored: Array<{ file: string; reason: string }>;
  covered: Array<{ file: string; test_file: string }>;
  needs_test: Array<{ file: string; suggested_test: string }>;
}

/**
 * Classifies changed files and maps logic to test relationships using the LLM File Router.
 */
export async function classifyPrFiles(
  changedFiles: string[],
  repoTestFiles: string[]
): Promise<FileClassificationResult | null> {
  if (changedFiles.length === 0) {
    return { ignored: [], covered: [], needs_test: [] };
  }

  const prompt = `### CHANGED FILES IN PR:
${changedFiles.map((f) => `- ${f}`).join("\n")}

### AVAILABLE TEST FILES ACROSS REPOSITORY:
${repoTestFiles.length > 0 ? repoTestFiles.map((f) => `- ${f}`).join("\n") : "(No existing test files found)"}`;

  const content = await callLlm(
    [
      { role: "system", content: FILE_ROUTER_PROMPT },
      { role: "user", content: prompt },
    ],
    {
      schema: {
        name: "file_router",
        schema: FILE_ROUTER_SCHEMA,
      },
    }
  );

  if (!content) {
    return null;
  }

  try {
    const parsed = JSON.parse(content) as FileClassificationResult;
    const availableSet = new Set(repoTestFiles);
    const changedSet = new Set(changedFiles);

    const validCovered: Array<{ file: string; test_file: string }> = [];
    const validNeedsTest: Array<{ file: string; suggested_test: string }> = [...(parsed.needs_test || [])];

    // 1. Recover file path in covered if model put test file in item.file
    for (const item of parsed.covered || []) {
      if (!changedSet.has(item.file)) {
        const itemStem = (path.basename(item.file, path.extname(item.file)).replace(/^test/i, "").split(".")[0] || "").toLowerCase();
        const match = changedFiles.find((cf) => {
          const cfStem = (path.basename(cf, path.extname(cf)).replace(/^test/i, "").split(".")[0] || "").toLowerCase();
          return Boolean(cfStem && itemStem && cfStem === itemStem);
        });
        if (match) {
          item.file = match;
        }
      }

      if (availableSet.has(item.test_file)) {
        validCovered.push(item);
      } else {
        validNeedsTest.push({
          file: item.file,
          suggested_test: item.test_file || `tests/test${path.basename(item.file)}`,
        });
      }
    }

    // 2. Recover file path in needs_test
    for (const item of validNeedsTest) {
      if (!changedSet.has(item.file)) {
        const itemStem = (path.basename(item.file, path.extname(item.file)).replace(/^test/i, "").split(".")[0] || "").toLowerCase();
        const match = changedFiles.find((cf) => {
          const cfStem = (path.basename(cf, path.extname(cf)).replace(/^test/i, "").split(".")[0] || "").toLowerCase();
          return Boolean(cfStem && itemStem && cfStem === itemStem);
        });
        if (match) {
          if (!item.suggested_test || item.suggested_test === match) {
            item.suggested_test = item.file;
          }
          item.file = match;
        } else if (changedFiles.length === 1 && changedFiles[0]) {
          if (!item.suggested_test) item.suggested_test = item.file;
          item.file = changedFiles[0];
        }
      }
    }

    // 3. Defense-in-depth: If item in needs_test actually has a matching test file in availableSet, promote to covered!
    const finalNeedsTest: Array<{ file: string; suggested_test: string }> = [];
    for (const item of validNeedsTest) {
      if (item.suggested_test && availableSet.has(item.suggested_test)) {
        validCovered.push({
          file: item.file,
          test_file: item.suggested_test,
        });
      } else {
        const candidates = getCandidateTestPaths(item.file);
        const existingCandidate = candidates.find((c) => availableSet.has(c));
        if (existingCandidate) {
          validCovered.push({
            file: item.file,
            test_file: existingCandidate,
          });
        } else {
          finalNeedsTest.push(item);
        }
      }
    }

    // Deduplicate across buckets so each changed file is in exactly one bucket
    const coveredSet = new Set(validCovered.map((c) => c.file));
    const dedupedNeedsTest = finalNeedsTest.filter((n) => !coveredSet.has(n.file));
    const dedupedIgnored = (parsed.ignored || []).filter(
      (i) => !coveredSet.has(i.file) && !dedupedNeedsTest.some((n) => n.file === i.file)
    );

    return {
      ignored: dedupedIgnored,
      covered: validCovered,
      needs_test: dedupedNeedsTest,
    };
  } catch (error) {
    console.error("Failed to parse file router response:", error);
    return null;
  }
}

export interface ReviewSession {
  testedFiles: Map<string, string>; // sourceFile -> testFile
  untestedFiles: Array<{ file: string; suggested_test: string }>;
  ignoredFiles: Array<{ file: string; reason: string }>;
  impactResults: Map<string, { needsTest: boolean; reason: string }>;
  flags: ReviewComment[];
}

export interface TestDetectorOptions {
  checkFileExists?: (filePath: string) => Promise<boolean>;
  repoTestFiles?: string[] | undefined;
  useRouter?: boolean | undefined;
}

export function isDedicatedTestFile(sourceFile: string, testFile: string): boolean {
  const sourceExt = path.extname(sourceFile);
  const sourceBase = path.basename(sourceFile, sourceExt);
  const sourceClean = sourceBase.replace(/^test/i, "").toLowerCase();
  const sourceStem = (sourceBase.split(".")[0] || sourceBase).replace(/^test/i, "").toLowerCase();

  const testExt = path.extname(testFile);
  const testBase = path.basename(testFile, testExt);
  const testClean = testBase.replace(/^test/i, "").replace(/\.(test|spec)$/i, "").toLowerCase();

  if (!sourceClean || !testClean) return false;
  if (sourceClean === testClean) return true;

  // Stem matching (e.g. reflections.repository -> testReflectionsRepo)
  return testClean.startsWith(sourceStem) || testClean.includes(sourceStem);
}

/**
 * Orchestrates test detection and verification using the blackboard session pattern.
 */
export async function runTestOrchestrator(
  chunks: FileDiffChunk[],
  options?: TestDetectorOptions
): Promise<ReviewComment[]> {
  const fileChecker = options?.checkFileExists ?? (async (p: string) => fs.existsSync(p));

  // Initialize session blackboard
  const session: ReviewSession = {
    testedFiles: new Map(),
    untestedFiles: [],
    ignoredFiles: [],
    impactResults: new Map(),
    flags: [],
  };

  const isTestPath = (f: string) =>
    /(^|\/)(tests?|__tests__)\//i.test(f) || /\.(test|spec)\.[jt]sx?$/i.test(f);

  const prTestFiles = chunks.map((c) => c.file).filter(isTestPath);
  const changedSourceFiles = chunks
    .map((c) => c.file)
    .filter((f) => !isTestPath(f) && isLogicFile(f));

  if (changedSourceFiles.length === 0) {
    return [];
  }

  let repoTestFiles = options?.repoTestFiles;
  if (!repoTestFiles) {
    const foundOnDisk = new Set<string>();
    for (const file of changedSourceFiles) {
      const candidates = getCandidateTestPaths(file);
      for (const cand of candidates) {
        if (await fileChecker(cand)) {
          foundOnDisk.add(cand);
        }
      }
    }
    repoTestFiles = Array.from(foundOnDisk);
  }

  const availableTestFiles = Array.from(
    new Set([...prTestFiles, ...repoTestFiles])
  );

  // Sub-Agent / Tool: classifyPrFiles (populates blackboard)
  const routerResult = options?.useRouter !== false
    ? await classifyPrFiles(changedSourceFiles, availableTestFiles)
    : null;

  if (routerResult) {
    for (const item of routerResult.ignored) {
      session.ignoredFiles.push(item);
    }
    for (const item of routerResult.covered) {
      session.testedFiles.set(item.file, item.test_file);
    }
    for (const item of routerResult.needs_test) {
      session.untestedFiles.push(item);
    }

    // Orchestrator: Process untested files (flag immediately with suggested path)
    for (const item of session.untestedFiles) {
      const chunk = chunks.find((c) => c.file === item.file);
      if (!chunk) continue;
      const firstLine = getFirstChangedLine(chunk.rawDiff);
      session.flags.push({
        file: item.file,
        line: firstLine,
        category: "MISSING_TEST",
        message: `No test file found for \`${item.file}\`. Logic files should have corresponding unit tests.`,
        suggestion: `Create a unit test file at \`${item.suggested_test}\`.`,
      });
    }

    // Orchestrator: Process covered files
    for (const [file, testFile] of session.testedFiles.entries()) {
      const chunk = chunks.find((c) => c.file === file);
      if (!chunk) continue;

      const isBehavioral = await verifyDiffNeedsTest(chunk.rawDiff);
      session.impactResults.set(file, isBehavioral);

      if (!isBehavioral.needsTest) {
        continue;
      }

      // Was the test file modified in this PR?
      const testChunk = chunks.find((c) => c.file === testFile);
      if (testChunk) {
        // If the test file is a 1:1 dedicated test file for this source file, trust it directly!
        if (isDedicatedTestFile(chunk.file, testFile)) {
          continue;
        }

        // Cross-layer or indirect test: verify semantic coverage with LLM
        const coverage = await verifyTestCoversDiff(chunk.rawDiff, testChunk.rawDiff);
        if (!coverage.coversChanges) {
          const firstLine = getFirstChangedLine(chunk.rawDiff);
          session.flags.push({
            file: chunk.file,
            line: firstLine,
            category: "MISSING_TEST",
            message: `Changes in \`${chunk.file}\` are not covered by modified tests in \`${testFile}\`. ${coverage.reason}`,
            suggestion: `Add or update test cases in \`${testFile}\` to cover these changes.`,
          });
        }
      } else {
        // Test file already exists in repo and was untouched in this PR -> satisfied! No flag.
      }
    }

    return session.flags;
  }

  // Fallback: Deterministic candidate check (used when router is bypassed or fails)
  const comments: ReviewComment[] = [];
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
        if (isDedicatedTestFile(chunk.file, touchedTest)) {
          continue;
        }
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

export const detectMissingTests = runTestOrchestrator;
