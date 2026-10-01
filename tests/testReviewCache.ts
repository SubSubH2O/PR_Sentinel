import assert from "node:assert";
import {
  hashDiff,
  getCachedReview,
  setCachedReview,
  clearPrCache,
} from "../src/engine/reviewCache.js";
import type { ReviewComment } from "../src/types/review.js";

console.log("Running Review Cache Unit Tests...");

const prKey = "owner/repo#42:src/auth.ts";
const diffA = "diff --git a/src/auth.ts\n+console.log('first commit');";
const diffB = "diff --git a/src/auth.ts\n+console.log('second commit');";

const hashA = hashDiff(diffA);
const hashB = hashDiff(diffB);

assert.notStrictEqual(hashA, hashB, "Different diffs must yield different hashes");

// 1. Initial get should miss
assert.strictEqual(getCachedReview(prKey, hashA), null, "Initial cache should be empty");

// 2. Set review comments and hit
const fakeComments: ReviewComment[] = [
  { file: "src/auth.ts", category: "MISSING_ERROR_HANDLING", message: "Unhandled error", line: 1 },
];
setCachedReview(prKey, hashA, fakeComments);
const hit = getCachedReview(prKey, hashA);
assert.deepStrictEqual(hit, fakeComments, "Cache should hit with stored comments");

// 3. Diff change should miss
const missOnChange = getCachedReview(prKey, hashB);
assert.strictEqual(missOnChange, null, "Cache must miss when diff hash changes");

// 4. PR closed eviction
clearPrCache("owner/repo#42");
assert.strictEqual(getCachedReview(prKey, hashA), null, "Cache must be cleared after clearPrCache");

console.log("✔ All Review Cache tests passed!");
