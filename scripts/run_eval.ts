import fs from "node:fs";
import path from "node:path";
import process from "node:process";
import { performance } from "node:perf_hooks";
import { reviewDiff } from "../src/engine/reviewer.js";
import { splitDiffIntoFiles } from "../src/engine/diffCleaner.js";
import type { ReviewCategory, ReviewComment } from "../src/types/review.js";

interface ExpectedIssue {
  category: ReviewCategory;
  file: string;
  line?: number;
}

interface EvalCase {
  id: string;
  description: string;
  diff: string;
  expectedIssues: ExpectedIssue[];
}

interface CaseResult {
  id: string;
  description: string;
  tp: number;
  fp: number;
  fn: number;
  durationMs: number;
  comments: ReviewComment[];
  errors: string[];
}

async function runEvaluation() {
  const datasetPath = path.resolve(process.cwd(), "tests/fixtures/eval_dataset.json");
  if (!fs.existsSync(datasetPath)) {
    console.error(`Evaluation dataset not found at ${datasetPath}`);
    process.exit(1);
  }

  let cases: EvalCase[];
  try {
    const rawData = fs.readFileSync(datasetPath, "utf-8");
    cases = JSON.parse(rawData);
  } catch (err: any) {
    console.error(`Failed to load or parse evaluation dataset at ${datasetPath}: ${err.message}`);
    process.exit(1);
  }

  console.log(`\n======================================================`);
  console.log(`🧪 PR SENTINEL EVALUATION HARNESS`);
  console.log(`Loaded ${cases.length} benchmark test cases from ${path.basename(datasetPath)}`);
  console.log(`======================================================\n`);

  let totalTP = 0;
  let totalFP = 0;
  let totalFN = 0;
  let totalDurationMs = 0;
  let cleanCasesCount = 0;
  let cleanCasesPassed = 0;

  const categoryStats: Record<string, { expected: number; caught: number; falseAlarms: number }> = {};

  const results: CaseResult[] = [];

  for (const [i, testCase] of cases.entries()) {
    process.stdout.write(`[${i + 1}/${cases.length}] Evaluating: ${testCase.id} ... `);

    const isCleanCase = testCase.expectedIssues.length === 0;
    if (isCleanCase) cleanCasesCount++;

    const start = performance.now();
    let comments: ReviewComment[] = [];
    try {
      const chunks = splitDiffIntoFiles(testCase.diff);
      const fileMap = new Map<string, string>();
      for (const c of chunks) {
        fileMap.set(c.file, c.rawDiff);
      }
      comments = await reviewDiff(testCase.diff, {
        getRepoFiles: async () => new Set(fileMap.keys()),
        getFileContent: async (p) => fileMap.get(p) ?? null,
      });
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : String(err);
      console.log(`❌ ERROR: ${msg}`);
      continue;
    }
    const durationMs = performance.now() - start;
    totalDurationMs += durationMs;

    // Track matching with one-to-one consumption
    const unmatchedExpected = [...testCase.expectedIssues];
    let caseTP = 0;
    let caseFP = 0;
    const errors: string[] = [];

    // Initialize category stats for expected issues
    for (const exp of testCase.expectedIssues) {
      const stats = (categoryStats[exp.category] ??= { expected: 0, caught: 0, falseAlarms: 0 });
      stats.expected++;
    }

    // Evaluate emitted comments
    for (const comment of comments) {
      const stats = (categoryStats[comment.category] ??= { expected: 0, caught: 0, falseAlarms: 0 });

      const matchIdx = unmatchedExpected.findIndex((exp) => {
        const tier1 = exp.category === comment.category && exp.file === comment.file;
        const tier2 =
          exp.line === undefined || comment.line === undefined || Math.abs(exp.line - comment.line) <= 3;
        return tier1 && tier2;
      });

      if (matchIdx !== -1) {
        caseTP++;
        stats.caught++;
        unmatchedExpected.splice(matchIdx, 1);
      } else {
        caseFP++;
        stats.falseAlarms++;
        errors.push(`False Positive: Flagged ${comment.category} at ${comment.file}:${comment.line ?? "?"}`);
      }
    }

    const caseFN = unmatchedExpected.length;
    for (const missed of unmatchedExpected) {
      errors.push(`False Negative: Missed ${missed.category} at ${missed.file}:${missed.line ?? "?"}`);
    }

    totalTP += caseTP;
    totalFP += caseFP;
    totalFN += caseFN;

    if (isCleanCase && comments.length === 0) {
      cleanCasesPassed++;
    }

    const passed = caseFP === 0 && caseFN === 0;
    console.log(passed ? `✔ PASS (${(durationMs / 1000).toFixed(2)}s)` : `⚠ MISMATCH (${(durationMs / 1000).toFixed(2)}s)`);

    results.push({
      id: testCase.id,
      description: testCase.description,
      tp: caseTP,
      fp: caseFP,
      fn: caseFN,
      durationMs,
      comments,
      errors,
    });

    if (i < cases.length - 1) {
      await new Promise((r) => setTimeout(r, 1200));
    }
  }

  // Calculate Global Aggregate Metrics with Zero-Division Guards
  const precision = totalTP + totalFP > 0 ? totalTP / (totalTP + totalFP) : (totalFN === 0 ? 1.0 : 0.0);
  const recall = totalTP + totalFN > 0 ? totalTP / (totalTP + totalFN) : 1.0;
  const f1 = precision + recall > 0 ? (2 * precision * recall) / (precision + recall) : 0.0;
  const cleanPassRate = cleanCasesCount > 0 ? (cleanCasesPassed / cleanCasesCount) * 100 : 100;
  const avgLatency = (totalDurationMs / cases.length / 1000).toFixed(2);

  console.log(`\n======================================================`);
  console.log(`📊 BENCHMARK SCORECARD`);
  console.log(`======================================================`);
  console.log(`Total Cases Evaluated : ${cases.length}`);
  console.log(`Average Latency       : ${avgLatency}s`);
  console.log(`Clean Diff Pass Rate  : ${cleanPassRate.toFixed(1)}% (${cleanCasesPassed}/${cleanCasesCount} false-positive-free)`);
  console.log(`------------------------------------------------------`);
  console.log(`Global Precision      : ${(precision * 100).toFixed(1)}%  (${totalTP}/${totalTP + totalFP} flagged issues real)`);
  console.log(`Global Recall         : ${(recall * 100).toFixed(1)}%  (${totalTP}/${totalTP + totalFN} expected issues caught)`);
  console.log(`Global F1-Score       : ${(f1 * 100).toFixed(1)}%`);
  console.log(`------------------------------------------------------`);

  console.log(`\nCategory Breakdown:`);
  console.log(`┌───────────────────────────┬──────────┬────────┬──────────────┐`);
  console.log(`│ Category                  │ Expected │ Caught │ False Alarms │`);
  console.log(`├───────────────────────────┼──────────┼────────┼──────────────┤`);
  for (const [cat, stats] of Object.entries(categoryStats)) {
    const padCat = cat.padEnd(25);
    const padExp = String(stats.expected).padEnd(8);
    const padCaught = String(stats.caught).padEnd(6);
    const padFalse = String(stats.falseAlarms).padEnd(12);
    console.log(`│ ${padCat} │ ${padExp} │ ${padCaught} │ ${padFalse} │`);
  }
  console.log(`└───────────────────────────┴──────────┴────────┴──────────────┘`);

  const failedCases = results.filter((r) => r.fp > 0 || r.fn > 0);
  if (failedCases.length > 0) {
    console.log(`\nDiscrepancies (${failedCases.length}):`);
    for (const fail of failedCases) {
      console.log(` • [${fail.id}] ${fail.description}`);
      for (const err of fail.errors) {
        console.log(`     ↳ ${err}`);
      }
    }
  } else {
    console.log(`\n✨ Perfect benchmark score! All cases matched ground truth.`);
  }
  console.log(`======================================================\n`);
}

runEvaluation();
