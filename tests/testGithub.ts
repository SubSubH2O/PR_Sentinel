import "dotenv/config";
import assert from "node:assert";
import { checkRepoFileExists, getPullRequestDiff, postReviewComment } from "../src/server/github.js";

console.log("=========================================");
console.log("RUNNING GITHUB CLIENT UNIT TESTS");
console.log("=========================================");

// 1. Verify function exports
console.log("1. Verifying function exports...");
assert.equal(typeof checkRepoFileExists, "function", "checkRepoFileExists should be a function");
assert.equal(typeof getPullRequestDiff, "function", "getPullRequestDiff should be a function");
assert.equal(typeof postReviewComment, "function", "postReviewComment should be a function");
console.log("   ✔ All expected functions are exported.");

// 2. Test checkRepoFileExists with real or fallback repo check
console.log("2. Testing checkRepoFileExists()...");
if (process.env.GITHUB_TOKEN) {
  // Test existing file in repo
  const exists = await checkRepoFileExists("SubSubH2O", "PR_Sentinel", "package.json");
  assert.equal(exists, true, "package.json should exist in PR_Sentinel repo");
  console.log("   ✔ Correctly verified existing file (package.json).");

  // Test non-existent file in repo
  const missing = await checkRepoFileExists("SubSubH2O", "PR_Sentinel", "this-file-does-not-exist-123.xyz");
  assert.equal(missing, false, "Non-existent file should return false");
  console.log("   ✔ Correctly handled 404 for missing file.");
} else {
  console.log("   ⚠ Skipping live GitHub API check (GITHUB_TOKEN not present in environment).");
}

console.log("=========================================");
console.log("ALL GITHUB CLIENT TESTS PASSED");
console.log("=========================================");
