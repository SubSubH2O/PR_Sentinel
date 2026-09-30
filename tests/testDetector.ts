import assert from "node:assert";
import {
  isLogicFile,
  getCandidateTestPaths,
  detectMissingTests,
  extractTestTitlesFromDiff,
  classifyPrFiles,
  isDedicatedTestFile,
} from "../src/engine/testDetector.js";

console.log("=========================================");
console.log("RUNNING TEST DETECTOR UNIT TESTS");
console.log("=========================================");

// 1. Tests for isLogicFile()
console.log("1. Testing isLogicFile()...");

// Should be recognized as logic files
assert.equal(isLogicFile("src/services/payment.ts"), true, "Should recognize TypeScript service as logic");
assert.equal(isLogicFile("src/engine/reviewer.ts"), true, "Should recognize TypeScript engine file as logic");
assert.equal(isLogicFile("src/utils/math.js"), true, "Should recognize JavaScript util as logic");
assert.equal(isLogicFile("src/components/Button.tsx"), true, "Should recognize TSX component as logic");

// Should be excluded
assert.equal(isLogicFile("tests/testReviewer.ts"), false, "Should exclude test folder file");
assert.equal(isLogicFile("src/services/payment.test.ts"), false, "Should exclude colocated .test.ts file");
assert.equal(isLogicFile("src/services/payment.spec.ts"), false, "Should exclude colocated .spec.ts file");
assert.equal(isLogicFile("src/types/review.d.ts"), false, "Should exclude TypeScript declaration file");
assert.equal(isLogicFile("package.json"), false, "Should exclude JSON file");
assert.equal(isLogicFile("README.md"), false, "Should exclude Markdown documentation");
assert.equal(isLogicFile("vite.config.ts"), false, "Should exclude build config file");
assert.equal(isLogicFile("src/__tests__/app.ts"), false, "Should exclude __tests__ folder file");
assert.equal(isLogicFile("tests/mocks/database.ts"), false, "Should exclude mock file");
assert.equal(isLogicFile("backend/src/db/migrate.ts"), false, "Should exclude database migration file");
assert.equal(isLogicFile("backend/src/db/pool.ts"), false, "Should exclude database pool file");
assert.equal(isLogicFile("backend/src/db/seed.ts"), false, "Should exclude database seed file");

console.log("   ✔ isLogicFile() passed all assertions.");

// 1B. Tests for isDedicatedTestFile()
console.log("1B. Testing isDedicatedTestFile()...");
assert.equal(isDedicatedTestFile("src/engine/testDetector.ts", "tests/testDetector.ts"), true);
assert.equal(isDedicatedTestFile("src/engine/reviewer.ts", "tests/testReviewer.ts"), true);
assert.equal(isDedicatedTestFile("src/services/billing.ts", "tests/testBilling.ts"), true);
assert.equal(isDedicatedTestFile("src/repositories/notes.repository.ts", "tests/unit/notes.routes.test.ts"), false);
console.log("   ✔ isDedicatedTestFile() passed all assertions.");

// 2. Tests for getCandidateTestPaths()
console.log("2. Testing getCandidateTestPaths()...");

const reviewerCandidates = getCandidateTestPaths("src/engine/reviewer.ts");
assert.ok(
  reviewerCandidates.includes("tests/testReviewer.ts"),
  "Should include tests/testReviewer.ts (used in this repo)"
);
assert.ok(
  reviewerCandidates.includes("tests/reviewer.test.ts"),
  "Should include tests/reviewer.test.ts"
);
assert.ok(
  reviewerCandidates.includes("tests/engine/reviewer.test.ts"),
  "Should include mirrored path tests/engine/reviewer.test.ts"
);
assert.ok(
  reviewerCandidates.includes("src/engine/reviewer.test.ts"),
  "Should include colocated test file src/engine/reviewer.test.ts"
);
assert.ok(
  reviewerCandidates.includes("src/engine/reviewer.spec.ts"),
  "Should include colocated spec file src/engine/reviewer.spec.ts"
);

const paymentCandidates = getCandidateTestPaths("src/services/payment.ts");
assert.ok(
  paymentCandidates.includes("tests/testPayment.ts"),
  "Should include tests/testPayment.ts"
);
assert.ok(
  paymentCandidates.includes("tests/services/payment.test.ts"),
  "Should include tests/services/payment.test.ts"
);

console.log("   ✔ getCandidateTestPaths() passed all assertions.");

// 3. Tests for detectMissingTests()
console.log("3. Testing detectMissingTests()...");

// Case A: Logic file without test anywhere (repo or PR)
const noTestChunks = [
  {
    file: "src/services/billing.ts",
    rawDiff: `diff --git a/src/services/billing.ts b/src/services/billing.ts
--- a/src/services/billing.ts
+++ b/src/services/billing.ts
@@ -1,3 +1,4 @@
 export function invoice() {
+  return 100;
 }`,
  },
];

const resNoTest = await detectMissingTests(noTestChunks, {
  checkFileExists: async () => false,
});
assert.equal(resNoTest.length, 1, "Should flag missing test file");
assert.equal(resNoTest[0]?.category, "MISSING_TEST");
assert.equal(resNoTest[0]?.file, "src/services/billing.ts");
assert.equal(resNoTest[0]?.line, 1);
console.log("   ✔ Case A: Flagged completely missing test file.");

// Case B: Logic file with test included in PR diff
const testIncludedChunks = [
  {
    file: "src/services/billing.ts",
    rawDiff: `diff --git a/src/services/billing.ts b/src/services/billing.ts
--- a/src/services/billing.ts
+++ b/src/services/billing.ts
@@ -1,3 +1,4 @@
 export function invoice() {
+  return 100;
 }`,
  },
  {
    file: "tests/testBilling.ts",
    rawDiff: `diff --git a/tests/testBilling.ts b/tests/testBilling.ts
--- a/tests/testBilling.ts
+++ b/tests/testBilling.ts
@@ -1,3 +1,5 @@
+it('invoices', () => {
+});`,
  },
];

const resTestIncluded = await detectMissingTests(testIncludedChunks, {
  checkFileExists: async () => false,
});
assert.equal(resTestIncluded.length, 0, "Should NOT flag when test is included in PR");
console.log("   ✔ Case B: Passed clean when test was updated in PR.");

// Case C: Test exists in repo, untouched in PR, diff has behavioral changes
const behavioralChunks = [
  {
    file: "src/services/billing.ts",
    rawDiff: `diff --git a/src/services/billing.ts b/src/services/billing.ts
--- a/src/services/billing.ts
+++ b/src/services/billing.ts
@@ -1,3 +1,6 @@
 export function invoice(amount: number) {
+  if (amount > 1000) {
+    return amount * 0.9;
+  }
   return amount;
 }`,
  },
];

const resBehavioral = await detectMissingTests(behavioralChunks, {
  checkFileExists: async (p) => p === "tests/testBilling.ts",
});
assert.equal(resBehavioral.length, 0, "Should NOT flag when test file already exists in repo");
console.log("   ✔ Case C: Trusted existing tests/testBilling.ts on disk without false positive.");

// Case D: Test exists in repo, untouched in PR, diff is pure variable rename
const renameChunks = [
  {
    file: "src/services/billing.ts",
    rawDiff: `diff --git a/src/services/billing.ts b/src/services/billing.ts
--- a/src/services/billing.ts
+++ b/src/services/billing.ts
@@ -1,3 +1,3 @@
-export function invoice(amt: number) {
-  return amt;
+export function invoice(amount: number) {
+  return amount;
 }`,
  },
];

const resRename = await detectMissingTests(renameChunks, {
  checkFileExists: async (p) => p === "tests/testBilling.ts",
});
assert.equal(resRename.length, 0, "Should NOT flag pure variable rename");
// Case E: Multi-layer integration test matching (e.g. tests/unit/notes.routes.test.ts covers src/repositories/notes.repository.ts)
console.log("4. Testing multi-layer integration test detection (notes.repository.ts -> tests/unit/notes.routes.test.ts)...");
const notesCandidates = getCandidateTestPaths("src/repositories/notes.repository.ts");
assert.ok(
  notesCandidates.includes("tests/unit/notes.routes.test.ts"),
  "Should include tests/unit/notes.routes.test.ts as candidate for notes.repository.ts"
);
assert.ok(
  notesCandidates.includes("tests/unit/notes.repository.test.ts"),
  "Should include tests/unit/notes.repository.test.ts"
);
assert.ok(
  notesCandidates.includes("tests/integration/notes.routes.test.ts"),
  "Should include tests/integration/notes.routes.test.ts"
);

// PR modifies notes.repository.ts and updates tests/unit/notes.routes.test.ts
const multiLayerPRChunks = [
  {
    file: "src/repositories/notes.repository.ts",
    rawDiff: `diff --git a/src/repositories/notes.repository.ts b/src/repositories/notes.repository.ts
--- a/src/repositories/notes.repository.ts
+++ b/src/repositories/notes.repository.ts
@@ -1,3 +1,4 @@
 export function getNotes() {
+  return db.query();
 }`,
  },
  {
    file: "tests/unit/notes.routes.test.ts",
    rawDiff: `diff --git a/tests/unit/notes.routes.test.ts b/tests/unit/notes.routes.test.ts
--- a/tests/unit/notes.routes.test.ts
+++ b/tests/unit/notes.routes.test.ts
@@ -1,3 +1,5 @@
+it('gets notes end to end', () => {
+});`,
  },
];

const resMultiLayer = await detectMissingTests(multiLayerPRChunks, {
  checkFileExists: async () => false,
});
assert.equal(resMultiLayer.length, 0, "Should NOT flag missing tests when covered by tests/unit/notes.routes.test.ts");
console.log("   ✔ Case E: Multi-layer PR passed clean.");

// Untouched in PR, but exists on disk at tests/unit/notes.routes.test.ts
const repoMultiLayerChunks = [
  {
    file: "src/repositories/notes.repository.ts",
    rawDiff: `diff --git a/src/repositories/notes.repository.ts b/src/repositories/notes.repository.ts
--- a/src/repositories/notes.repository.ts
+++ b/src/repositories/notes.repository.ts
@@ -1,3 +1,6 @@
 export function getNotes() {
+  if (isAdmin) return [];
   return db.query();
 }`,
  },
];

const resExistingIntegration = await detectMissingTests(repoMultiLayerChunks, {
  checkFileExists: async (p) => p === "tests/unit/notes.routes.test.ts",
});
assert.equal(resExistingIntegration.length, 0, "Should NOT flag when test file already exists in repo");
console.log("   ✔ Case F: Trusted existing tests/unit/notes.routes.test.ts without false positive.");

// 5. Testing extractTestTitlesFromDiff()
console.log("5. Testing extractTestTitlesFromDiff()...");
const sampleDiff = `
+ it("archives a note", async () => {});
+ test('deletes note', () => {});
  describe("notes api", () => {});
+ console.log("7. Testing classifyPrFiles() with monorepo structure...");
+ // Case H: Testing classifyPrFiles() with monorepo structure
`;
const extracted = extractTestTitlesFromDiff(sampleDiff);
assert.ok(extracted.includes("archives a note"));
assert.ok(extracted.includes("deletes note"));
assert.ok(extracted.includes("notes api"));
assert.ok(extracted.some((t) => t.includes("Testing classifyPrFiles()")));
console.log("   ✔ extractTestTitlesFromDiff() extracted all test titles, logs, and case comments.");

// Case G: Unrelated test update in PR does not cover new function
console.log("6. Testing semantic coverage check with unrelated test diff...");
const unrelatedTestChunks = [
  {
    file: "src/repositories/notes.repository.ts",
    rawDiff: `diff --git a/src/repositories/notes.repository.ts b/src/repositories/notes.repository.ts
--- a/src/repositories/notes.repository.ts
+++ b/src/repositories/notes.repository.ts
@@ -1,3 +1,6 @@
+export function archiveNote(id: string) {
+  return db.update({ archived: true });
+}`,
  },
  {
    file: "tests/unit/notes.routes.test.ts",
    rawDiff: `diff --git a/tests/unit/notes.routes.test.ts b/tests/unit/notes.routes.test.ts
--- a/tests/unit/notes.routes.test.ts
+++ b/tests/unit/notes.routes.test.ts
@@ -1,3 +1,4 @@
-it('creates a note with valid title', () => {
+it('creates a note with valid title and author', () => {
 });`,
  },
];

const resUnrelated = await detectMissingTests(unrelatedTestChunks, {
  checkFileExists: async () => false,
});
assert.equal(resUnrelated.length, 1, "Should flag missing test coverage when test diff is unrelated");
assert.ok(resUnrelated[0]?.message.includes("are not covered by modified tests"));
console.log("   ✔ Case G: Caught unrelated test modification.");

// 7. Testing classifyPrFiles() with monorepo structure
console.log("7. Testing classifyPrFiles() with monorepo structure...");
const monorepoChanged = [
  "backend/src/db/migrate.ts",
  "backend/src/db/pool.ts",
  "frontend/src/components/Header.tsx",
  "frontend/src/api/notesApi.ts",
];
const monorepoTests = [
  "backend/tests/integration/notes.routes.test.ts",
  "frontend/tests/unit/NoteList.test.tsx",
];

const routingResult = await classifyPrFiles(monorepoChanged, monorepoTests);
assert.ok(routingResult !== null, "Routing result should not be null");
const ignoredFiles = routingResult!.ignored.map((i) => i.file);
assert.ok(ignoredFiles.includes("backend/src/db/migrate.ts"), "migrate.ts should be classified as ignored");
assert.ok(ignoredFiles.includes("backend/src/db/pool.ts"), "pool.ts should be classified as ignored");

const needsTestFiles = routingResult!.needs_test.map((n) => n.file);
assert.ok(needsTestFiles.includes("frontend/src/components/Header.tsx"), "Header.tsx should be in needs_test");
console.log("   ✔ Case H: LLM File Router correctly classified monorepo files.");

// 8. Testing Orchestrator with reviewer.ts + testUltimatePipeline.ts (untouched repo test)
console.log("8. Testing Orchestrator with reviewer.ts and testUltimatePipeline.ts on disk...");
const reviewerChunks = [
  {
    file: "src/engine/reviewer.ts",
    rawDiff: `diff --git a/src/engine/reviewer.ts b/src/engine/reviewer.ts
--- a/src/engine/reviewer.ts
+++ b/src/engine/reviewer.ts
@@ -46,3 +46,8 @@
   const ssrfComments = detectSsrfAndPrivateIps(activeChunks);
+  const repoTestFiles = options?.repoTestFiles;
+  const missingTestComments = await detectMissingTests(activeChunks, { repoTestFiles });
`,
  },
];

const resReviewer = await detectMissingTests(reviewerChunks, {
  repoTestFiles: ["tests/testReviewer.ts", "tests/testUltimatePipeline.ts", "tests/testDetector.ts"],
});
assert.equal(resReviewer.length, 0, "Should NOT flag reviewer.ts when testReviewer.ts covers it");
console.log("   ✔ Case I: Orchestrator correctly recognized testReviewer.ts on disk and passed clean.");

console.log("=========================================");
console.log("ALL UNIT TESTS PASSED SUCCESSFULLY");
console.log("=========================================");

