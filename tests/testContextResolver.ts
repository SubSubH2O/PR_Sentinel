import assert from "node:assert";
import {
  extractLocalImports,
  resolveImportToFile,
  extractLocalImportsWithSymbols,
  sliceContextSnippet,
} from "../src/engine/contextResolver.js";

console.log("=========================================");
console.log("RUNNING CONTEXT RESOLVER UNIT TESTS");
console.log("=========================================");

// 1. Single-line ESM import
console.log("1. Testing single-line ESM imports...");
const singleLineDiff = `
diff --git a/src/app.ts b/src/app.ts
--- a/src/app.ts
+++ b/src/app.ts
@@ -1,3 +1,4 @@
 import express from "express";
+import { calculateTax } from "./services/tax.js";
+import authService from "../auth/index.js";
`;
const singleLineResult = extractLocalImports(singleLineDiff);
assert.deepStrictEqual(
  singleLineResult,
  ["./services/tax.js", "../auth/index.js"],
  "Should extract local relative ESM imports"
);
console.log("   ✔ Single-line ESM imports extracted correctly.");

// 2. Multi-line ESM import
console.log("2. Testing multi-line ESM imports...");
const multiLineDiff = `
+import {
+  validateToken,
+  decodePayload,
+} from "../auth/jwt.js";
`;
const multiLineResult = extractLocalImports(multiLineDiff);
assert.deepStrictEqual(
  multiLineResult,
  ["../auth/jwt.js"],
  "Should extract relative path from multi-line ESM import closing line"
);
console.log("   ✔ Multi-line ESM imports extracted correctly.");

// 3. CommonJS require
console.log("3. Testing CommonJS require imports...");
const cjsDiff = `
+const logger = require("./logger.js");
+const { helper } = require('../utils/helper.js');
`;
const cjsResult = extractLocalImports(cjsDiff);
assert.deepStrictEqual(
  cjsResult,
  ["./logger.js", "../utils/helper.js"],
  "Should extract relative paths from require() calls"
);
console.log("   ✔ CommonJS require imports extracted correctly.");

// 4. Third-party packages should be ignored
console.log("4. Testing third-party package filtering...");
const thirdPartyDiff = `
+import express from "express";
+import { z } from "zod";
+const dotenv = require("dotenv");
`;
const thirdPartyResult = extractLocalImports(thirdPartyDiff);
assert.deepStrictEqual(
  thirdPartyResult,
  [],
  "Should ignore non-relative package imports"
);
console.log("   ✔ Third-party package imports correctly ignored.");

// 5. Diff headers, deleted lines, unchanged lines, and plain text
console.log("5. Testing edge cases (headers, deletions, non-import lines)...");
const edgeCasesDiff = `
diff --git a/src/index.ts b/src/index.ts
--- a/src/index.ts
+++ b/src/index.ts
@@ -1,5 +1,5 @@
-import { deleted } from "./deleted.js";
 import { unchanged } from "./unchanged.js";
+import { added } from "./added.js";
+import { duplicate } from "./added.js";
+const message = "Visit ./relative/docs for help";
`;
const edgeCasesResult = extractLocalImports(edgeCasesDiff);
assert.deepStrictEqual(
  edgeCasesResult,
  ["./added.js"],
  "Should only capture added import, deduplicate it, and ignore headers, deletions, and plain strings"
);
console.log("   ✔ Edge cases and deduplication passed.");

// 6. Testing resolveImportToFile
console.log("6. Testing resolveImportToFile()...");
const mockRepoFiles = new Set([
  "src/engine/prompts.ts",
  "src/services/tax.ts",
  "src/auth/index.ts",
  "src/config/schema.json",
  "src/components/Header.tsx",
]);

// Case 6a: Extensionless relative import
const resolvedTax = resolveImportToFile("src/routes/checkout.ts", "../services/tax", mockRepoFiles);
assert.strictEqual(resolvedTax, "src/services/tax.ts", "Should resolve extensionless import to .ts file");

// Case 6b: TypeScript ESM quirk (.js in import, .ts on disk)
const resolvedPrompt = resolveImportToFile("src/engine/reviewer.ts", "./prompts.js", mockRepoFiles);
assert.strictEqual(resolvedPrompt, "src/engine/prompts.ts", "Should resolve TS ESM .js import to .ts file");

// Case 6c: Directory index resolution
const resolvedAuth = resolveImportToFile("src/index.ts", "./auth", mockRepoFiles);
assert.strictEqual(resolvedAuth, "src/auth/index.ts", "Should resolve folder import to /index.ts");

// Case 6d: Exact file match (e.g. JSON asset)
const resolvedJson = resolveImportToFile("src/engine/reviewer.ts", "../config/schema.json", mockRepoFiles);
assert.strictEqual(resolvedJson, "src/config/schema.json", "Should resolve exact file match");

// Case 6e: Non-existent file
const resolvedMissing = resolveImportToFile("src/app.ts", "./missingModule", mockRepoFiles);
assert.strictEqual(resolvedMissing, null, "Should return null for unresolvable files without crashing");

// 7. Testing extractLocalImportsWithSymbols
console.log("7. Testing extractLocalImportsWithSymbols()...");
const complexImportsDiff = `
diff --git a/src/app.ts b/src/app.ts
--- a/src/app.ts
+++ b/src/app.ts
@@ -1,5 +1,15 @@
+import { calculateTax, formatTotal as totalFormatter } from "./services/tax.js";
+import authService from "../auth/index.js";
+import {
+  validateToken,
+  decodePayload
+} from "../auth/jwt.js";
+const { logger } = require("./logger.js");
+const db = require("./db.js");
+import express from "express";
`;
const symbolResults = extractLocalImportsWithSymbols(complexImportsDiff);
assert.strictEqual(symbolResults.length, 5, "Should extract 5 distinct local imports");
assert.deepStrictEqual(
  symbolResults.find(r => r.path === "./services/tax.js")?.symbols,
  ["calculateTax", "formatTotal"],
  "Should extract named symbols and ignore aliases"
);
assert.deepStrictEqual(
  symbolResults.find(r => r.path === "../auth/jwt.js")?.symbols,
  ["validateToken", "decodePayload"],
  "Should extract multiline ESM symbols"
);
assert.deepStrictEqual(
  symbolResults.find(r => r.path === "../auth/index.js")?.symbols,
  ["authService"],
  "Should extract default ESM import symbol"
);
assert.deepStrictEqual(
  symbolResults.find(r => r.path === "./logger.js")?.symbols,
  ["logger"],
  "Should extract CJS destructured symbol"
);
assert.deepStrictEqual(
  symbolResults.find(r => r.path === "./db.js")?.symbols,
  ["db"],
  "Should extract CJS default symbol"
);
console.log("   ✔ extractLocalImportsWithSymbols() passed all cases.");

// 8. Testing sliceContextSnippet
console.log("8. Testing sliceContextSnippet()...");
const smallContent = "export function a() {}\nexport function b() {}";
assert.strictEqual(
  sliceContextSnippet(smallContent, ["a"], 150),
  smallContent,
  "Should return whole file if small"
);

const largeLines = Array.from({ length: 300 }, (_, i) => `line ${i}`);
largeLines[210] = "export function calculateTax(amount: number) { return amount * 0.1; }";
largeLines[280] = "export function formatCurrency(amount: number) { return `$${amount}`; }";
const largeContent = largeLines.join("\n");

const sliced = sliceContextSnippet(largeContent, ["calculateTax"], 100);
assert.ok(sliced.includes("calculateTax"), "Snippet must include target symbol");
assert.ok(sliced.includes("line 205"), "Snippet must include context lines before symbol");
assert.ok(!sliced.includes("line 50"), "Snippet must exclude unrelated earlier lines");

console.log("   ✔ sliceContextSnippet() passed small and large file cases.");

// 9. Testing Re-exports (export { x } from './y')
console.log("9. Testing re-exports...");
const reExportDiff = `
+export { calculateTax, formatCurrency as format } from "./services/tax.js";
+export * from "./utils/helper.js";
`;
const reExportResult = extractLocalImportsWithSymbols(reExportDiff);
assert.strictEqual(reExportResult.length, 2, "Should capture both re-exports");
assert.deepStrictEqual(
  reExportResult.find(r => r.path === "./services/tax.js")?.symbols,
  ["calculateTax", "formatCurrency"],
  "Should extract re-exported symbols"
);
console.log("   ✔ Re-exports extracted correctly.");

// 10. Testing Overlapping Symbol Windows
console.log("10. Testing overlapping symbol windows...");
const overlapLines = Array.from({ length: 300 }, (_, i) => `line ${i}`);
overlapLines[150] = "export function firstHelper() {}";
overlapLines[160] = "export function secondHelper() {}"; // only 10 lines apart!
const overlapContent = overlapLines.join("\n");

const overlapSnippet = sliceContextSnippet(overlapContent, ["firstHelper", "secondHelper"], 100);
assert.ok(overlapSnippet.includes("firstHelper"), "Must include firstHelper");
assert.ok(overlapSnippet.includes("secondHelper"), "Must include secondHelper");
// Ensure no duplicate lines
const snippetLineArray = overlapSnippet.split("\n");
const uniqueLines = new Set(snippetLineArray.filter(l => !l.startsWith("// ...")));
const nonSkippedLines = snippetLineArray.filter(l => !l.startsWith("// ..."));
assert.strictEqual(
  nonSkippedLines.length,
  uniqueLines.size,
  "Overlapping windows must not produce duplicate lines"
);
console.log("   ✔ Overlapping windows merged seamlessly without duplicates.");

// 11. Testing Uncommitted / Non-existent File Resolution
console.log("11. Testing uncommitted / missing file resolution...");
const repoTree = new Set(["src/existing.ts"]);
const resolvedUncommitted = resolveImportToFile(
  "src/routes/app.ts",
  "./uncommittedService.js",
  repoTree
);
assert.strictEqual(
  resolvedUncommitted,
  null,
  "Should return null for uncommitted file without throwing errors"
);
console.log("   ✔ Uncommitted file gracefully resolved to null.");

console.log("=========================================");
console.log("ALL CONTEXT RESOLVER TESTS PASSED");
console.log("=========================================");



