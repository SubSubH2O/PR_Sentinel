import "dotenv/config";
import assert from "node:assert";
import {
  checkRepoFileExists,
  getPullRequestDiff,
  postReviewComment,
  getRepoFiles,
  getFileContent,
} from "../src/server/github.js";

console.log("=========================================");
console.log("RUNNING GITHUB CLIENT UNIT TESTS");
console.log("=========================================");

// 1. Verify function exports
console.log("1. Verifying function exports...");
assert.equal(typeof checkRepoFileExists, "function", "checkRepoFileExists should be a function");
assert.equal(typeof getPullRequestDiff, "function", "getPullRequestDiff should be a function");
assert.equal(typeof postReviewComment, "function", "postReviewComment should be a function");
assert.equal(typeof getRepoFiles, "function", "getRepoFiles should be a function");
assert.equal(typeof getFileContent, "function", "getFileContent should be a function");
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

  // 3. Test getRepoFiles()
  console.log("3. Testing getRepoFiles()...");
  const files = await getRepoFiles("SubSubH2O", "PR_Sentinel", "main");
  assert.ok(files instanceof Set, "getRepoFiles should return a Set");
  assert.ok(files.has("package.json"), "Tree should contain package.json");
  assert.ok(files.has("src/engine/reviewer.ts"), "Tree should contain src/engine/reviewer.ts");
  console.log(`   ✔ Successfully fetched repo tree with ${files.size} files.`);

  // 4. Test getFileContent()
  console.log("4. Testing getFileContent()...");
  const content = await getFileContent("SubSubH2O", "PR_Sentinel", "package.json", "main", 5);
  assert.ok(content !== null, "Content should not be null");
  assert.ok(content.includes('"name": "pr_sentinel"'), "Content should contain package name");
  const lineCount = content.split("\n").length;
  assert.ok(lineCount <= 5, `Line count should be <= 5, got ${lineCount}`);
  console.log("   ✔ Successfully fetched, decoded, and truncated file content.");

  const missingContent = await getFileContent("SubSubH2O", "PR_Sentinel", "non-existent-xyz.ts", "main");
  assert.strictEqual(missingContent, null, "Missing file should return null");
  console.log("   ✔ Correctly returned null for missing file.");
} else {
  console.log("   ⚠ Skipping live GitHub API check (GITHUB_TOKEN not present in environment).");
}

console.log("=========================================");
console.log("ALL GITHUB CLIENT TESTS PASSED");
console.log("=========================================");

