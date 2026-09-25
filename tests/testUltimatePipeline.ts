import assert from "node:assert";
import { reviewDiff } from "../src/engine/reviewer.js";

console.log("=================================================");
console.log("RUNNING ULTIMATE OMNIBUS PIPELINE INTEGRATION TEST");
console.log("=================================================");

/**
 * Single realistic multi-file PR diff containing:
 * 1. src/api/auth.ts       ➔ Hardcoded secret (Gitleaks Gate)
 * 2. src/services/cloud.ts ➔ AWS Metadata IP (SSRF Gate)
 * 3. src/services/billing.ts ➔ New logic file without tests (Missing Test Gate)
 * 4. src/routes/order.ts    ➔ Imports calc.ts, unguarded JSON.parse (Context + AI Gate)
 * 5. tests/api.test.ts      ➔ Hardcoded localhost (SSRF Gate must ignore test files)
 */
const FAKE_STRIPE_KEY = "sk_live_" + "51NzT1234567890abcdefghijklmn";

const ULTIMATE_PR_DIFF = `
diff --git a/src/api/auth.ts b/src/api/auth.ts
new file mode 100644
--- /dev/null
+++ b/src/api/auth.ts
@@ -0,0 +1,5 @@
+export function getStripeKey(): string {
+  const key = "${FAKE_STRIPE_KEY}";
+  return key;
+}
+
diff --git a/src/services/cloud.ts b/src/services/cloud.ts
new file mode 100644
--- /dev/null
+++ b/src/services/cloud.ts
@@ -0,0 +1,6 @@
+export async function fetchInstanceMetadata(): Promise<string> {
+  const endpoint = "http://169.254.169.254/latest/meta-data/iam/security-credentials/";
+  const res = await fetch(endpoint);
+  return res.text();
+}
+
diff --git a/src/services/billing.ts b/src/services/billing.ts
new file mode 100644
--- /dev/null
+++ b/src/services/billing.ts
@@ -0,0 +1,6 @@
+export function calculateTax(amount: number, rate: number): number {
+  if (rate < 0) throw new Error("Invalid rate");
+  return amount * rate;
+}
+
diff --git a/src/routes/order.ts b/src/routes/order.ts
new file mode 100644
--- /dev/null
+++ b/src/routes/order.ts
@@ -0,0 +1,9 @@
+import { calculateDiscount } from "../utils/calc.js";
+
+export function processOrder(payload: string) {
+  const data = JSON.parse(payload);
+  const discount = calculateDiscount(data.price, data.coupon);
+  return { price: data.price - discount };
+}
+
diff --git a/tests/api.test.ts b/tests/api.test.ts
new file mode 100644
--- /dev/null
+++ b/tests/api.test.ts
@@ -0,0 +1,5 @@
+import { test } from "node:test";
+test("local test connection", () => {
+  const localUrl = "http://localhost:3000/health";
+});
+`;

// Mock repository state for context enrichment & missing test detection
const mockRepoTree = new Set<string>([
  "src/utils/calc.ts",
  "package.json",
  "tsconfig.json"
]);

const mockCalcContent = `
export function calculateDiscount(price: number, coupon?: string): number {
  if (coupon === "SUMMER") {
    return price * 0.2;
  }
  return 0;
}
`;

async function runUltimateTest() {
  console.log("Executing reviewDiff() on multi-file PR diff...");
  const startTime = Date.now();

  const comments = await reviewDiff(ULTIMATE_PR_DIFF, {
    getRepoFiles: async () => mockRepoTree,
    getFileContent: async (path: string) => {
      if (path === "src/utils/calc.ts") return mockCalcContent;
      return null;
    },
    checkFileExists: async () => false // No test files exist in repo for billing.ts
  });

  const duration = Date.now() - startTime;
  console.log(`Pipeline completed in ${duration}ms with ${comments.length} comments generated.`);
  console.log(JSON.stringify(comments, null, 2));

  // --- ASSERTIONS ACROSS ALL 5 GATES ---

  // 1. Gitleaks Gate
  const secretComment = comments.find(c => c.file === "src/api/auth.ts" && c.category === "SECRET_LEAK");
  assert.ok(secretComment, "Gate 1: Should detect hardcoded Stripe secret in src/api/auth.ts");
  console.log("✔ Gate 1 Passed: Gitleaks caught secret leak.");

  // 2. SSRF & Private IP Gate
  const ssrfComment = comments.find(c => c.file === "src/services/cloud.ts" && c.category === "SSRF_OR_PRIVATE_IP");
  assert.ok(ssrfComment, "Gate 2: Should detect cloud metadata 169.254.169.254 in src/services/cloud.ts");
  assert.ok(ssrfComment?.message.includes("[CRITICAL]"), "Gate 2: SSRF comment must be CRITICAL severity");
  console.log("✔ Gate 2 Passed: SSRF Gate caught cloud metadata IP.");

  // 3. Missing Test Gate
  const missingTestComment = comments.find(c => c.file === "src/services/billing.ts" && c.category === "MISSING_TEST");
  assert.ok(missingTestComment, "Gate 3: Should detect missing test for new file src/services/billing.ts");
  console.log("✔ Gate 3 Passed: Test Detector flagged untested new logic file.");

  // 4. Context Enrichment + AI Semantic Review Gate
  const aiComment = comments.find(c => c.file === "src/routes/order.ts" && c.category === "MISSING_ERROR_HANDLING");
  assert.ok(aiComment, "Gate 4: AI Reviewer should flag unguarded JSON.parse in src/routes/order.ts");
  console.log("✔ Gate 4 Passed: Context enrichment & AI caught unhandled JSON.parse.");

  // 5. Test File SSRF Immunity
  const testFileComment = comments.find(c => c.file === "tests/api.test.ts");
  assert.strictEqual(testFileComment, undefined, "Gate 5: Test file localhost usage must NOT generate review comments");
  console.log("✔ Gate 5 Passed: Test file correctly ignored by SSRF and AI gates.");

  // 6. Code Gate (Defense-in-depth: No phantom comments on referenced context files)
  const calcFileComment = comments.find(c => c.file === "src/utils/calc.ts");
  assert.strictEqual(calcFileComment, undefined, "Gate 6: Code Gate must strictly prevent any comments on read-only reference files");
  console.log("✔ Gate 6 Passed: Code Gate prevented any hallucinated comments on referenced file.");

  console.log("\n=================================================");
  console.log("🎉 ALL GATES IN ULTIMATE PIPELINE TEST PASSED! 🎉");
  console.log("=================================================");
}

runUltimateTest().catch((err) => {
  console.error("Ultimate test failed:", err);
  process.exit(1);
});
