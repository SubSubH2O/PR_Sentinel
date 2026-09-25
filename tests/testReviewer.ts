import { reviewDiff } from "../src/engine/reviewer.js";

const FAKE_STRIPE_KEY = "sk_live_" + "51NzT1234567890abcdefghijklmn";
const FAKE_GITHUB_TOKEN = "ghp_" + "123456789012345678901234567890123456";

const badSecretDiff = `
diff --git a/src/services/payment.ts b/src/services/payment.ts
--- a/src/services/payment.ts
+++ b/src/services/payment.ts
@@ -10,3 +10,4 @@
 export function processPayment() {
+  const stripeApiKey = "${FAKE_STRIPE_KEY}";
   return true;
 }
`;

const safeEnvVarDiff = `
diff --git a/src/services/payment.ts b/src/services/payment.ts
--- a/src/services/payment.ts
+++ b/src/services/payment.ts
@@ -10,3 +10,4 @@
 export function processPayment() {
+  const stripeApiKey = process.env.STRIPE_API_KEY;
   return true;
 }
`;

const githubTokenDiff = `
diff --git a/src/services/github.ts b/src/services/github.ts
--- a/src/services/github.ts
+++ b/src/services/github.ts
@@ -1,3 +1,4 @@
 export function getClient() {
+  const token = "${FAKE_GITHUB_TOKEN}";
   return token;
 }
`;

const cleanMathDiff = `
diff --git a/src/utils/math.ts b/src/utils/math.ts
--- a/src/utils/math.ts
+++ b/src/utils/math.ts
@@ -1,4 +1,5 @@
 export function add(a: number, b: number): number {
+  // Return sum of two numbers
   return a + b;
 }
diff --git a/tests/testMath.ts b/tests/testMath.ts
--- a/tests/testMath.ts
+++ b/tests/testMath.ts
@@ -1,2 +1,4 @@
+it('adds numbers', () => {});
`;

const syncJsonParseDiff = `
diff --git a/src/utils/parser.ts b/src/utils/parser.ts
--- a/src/utils/parser.ts
+++ b/src/utils/parser.ts
@@ -1,3 +1,4 @@
 export function parseConfig(raw: string) {
+  return JSON.parse(raw);
 }
`;

const handledIoDiff = `
diff --git a/src/services/user.ts b/src/services/user.ts
--- a/src/services/user.ts
+++ b/src/services/user.ts
@@ -5,3 +5,10 @@
 export async function getUserProfile(userId: string) {
+  try {
+    const response = await fetch("https://api.github.com/users/" + userId);
+    return await response.json();
+  } catch (error) {
+    console.error("Failed to load user profile:", error);
+    return null;
+  }
 }
diff --git a/tests/testUser.ts b/tests/testUser.ts
--- a/tests/testUser.ts
+++ b/tests/testUser.ts
@@ -1,2 +1,4 @@
+it('gets profile', () => {});
`;

const commentedParseDiff = `
diff --git a/src/demo.ts b/src/demo.ts
--- a/src/demo.ts
+++ b/src/demo.ts
@@ -1,4 +1,5 @@
 export function test() {
+  // const data = JSON.parse(str);
   return true;
 }
`;

const commentedSecretDiff = `
diff --git a/src/demo.ts b/src/demo.ts
--- a/src/demo.ts
+++ b/src/demo.ts
@@ -1,4 +1,5 @@
 export function test() {
+  // TODO: remove stripe key ${FAKE_STRIPE_KEY}
   return true;
 }
`;

const missingTestNewFileDiff = `
diff --git a/src/services/billing.ts b/src/services/billing.ts
--- a/src/services/billing.ts
+++ b/src/services/billing.ts
@@ -1,3 +1,4 @@
 export function invoice() {
+  return 100;
 }
`;

const untouchedTestBehavioralDiff = `
diff --git a/src/services/billing.ts b/src/services/billing.ts
--- a/src/services/billing.ts
+++ b/src/services/billing.ts
@@ -1,3 +1,6 @@
 export function invoice(amount: number) {
+  if (amount > 1000) {
+    return amount * 0.9;
+  }
   return amount;
 }
`;

const untouchedTestRenameDiff = `
diff --git a/src/services/billing.ts b/src/services/billing.ts
--- a/src/services/billing.ts
+++ b/src/services/billing.ts
@@ -1,3 +1,3 @@
-export function invoice(amt: number) {
-  return amt;
+export function invoice(amount: number) {
  return amount;
 }
`;

const testIncludedDiff = `
diff --git a/src/services/billing.ts b/src/services/billing.ts
--- a/src/services/billing.ts
+++ b/src/services/billing.ts
@@ -1,3 +1,4 @@
 export function invoice() {
+  return 100;
 }
diff --git a/tests/testBilling.ts b/tests/testBilling.ts
--- a/tests/testBilling.ts
+++ b/tests/testBilling.ts
@@ -1,2 +1,4 @@
+it('tests billing', () => {
+});
`;

async function runTestSuite() {
  const assumeTestsExist = { checkFileExists: async () => true };

  console.log("=========================================");
  console.log("TEST 1: Stripe Secret Key (Expect: SECRET_LEAK)");
  const res1 = await reviewDiff(badSecretDiff, assumeTestsExist);
  console.log(JSON.stringify(res1, null, 2));

  console.log("\n=========================================");
  console.log("TEST 2: Safe process.env (Expect: [])");
  const res2 = await reviewDiff(safeEnvVarDiff, assumeTestsExist);
  console.log(JSON.stringify(res2, null, 2));

  console.log("\n=========================================");
  console.log("TEST 3: GitHub Token Leak (Expect: SECRET_LEAK)");
  const res3 = await reviewDiff(githubTokenDiff, assumeTestsExist);
  console.log(JSON.stringify(res3, null, 2));

  console.log("\n=========================================");
  console.log("TEST 4: Clean Math (Expect: [])");
  const res4 = await reviewDiff(cleanMathDiff, assumeTestsExist);
  console.log(JSON.stringify(res4, null, 2));

  console.log("\n=========================================");
  console.log("TEST 5: Unguarded JSON.parse (Expect: MISSING_ERROR_HANDLING)");
  const res5 = await reviewDiff(syncJsonParseDiff, assumeTestsExist);
  console.log(JSON.stringify(res5, null, 2));

  console.log("\n=========================================");
  console.log("TEST 6: Handled try/catch (Expect: [])");
  const res6 = await reviewDiff(handledIoDiff, assumeTestsExist);
  console.log(JSON.stringify(res6, null, 2));

  console.log("\n=========================================");
  console.log("TEST 7: Commented-out JSON.parse (Expect: [])");
  const res7 = await reviewDiff(commentedParseDiff, assumeTestsExist);
  console.log(JSON.stringify(res7, null, 2));

  console.log("\n=========================================");
  console.log("TEST 8: Commented-out Secret (Expect: SECRET_LEAK)");
  const res8 = await reviewDiff(commentedSecretDiff, assumeTestsExist);
  console.log(JSON.stringify(res8, null, 2));

  console.log("\n=========================================");
  console.log("TEST 9: Missing Test for New Logic File (Expect: MISSING_TEST)");
  const res9 = await reviewDiff(missingTestNewFileDiff, { checkFileExists: async () => false });
  console.log(JSON.stringify(res9, null, 2));

  console.log("\n=========================================");
  console.log("TEST 10: Untouched Test with Behavioral Change (Expect: MISSING_TEST)");
  const res10 = await reviewDiff(untouchedTestBehavioralDiff, {
    checkFileExists: async (p) => p === "tests/testBilling.ts",
  });
  console.log(JSON.stringify(res10, null, 2));

  console.log("\n=========================================");
  console.log("TEST 11: Untouched Test with Variable Rename (Expect: [])");
  const res11 = await reviewDiff(untouchedTestRenameDiff, {
    checkFileExists: async (p) => p === "tests/testBilling.ts",
  });
  console.log(JSON.stringify(res11, null, 2));

  console.log("\n=========================================");
  console.log("TEST 12: Test Included in PR Diff (Expect: [])");
  const res12 = await reviewDiff(testIncludedDiff, { checkFileExists: async () => false });
  console.log(JSON.stringify(res12, null, 2));

  console.log("\n=========================================");
  console.log("TEST 13: Context Enrichment with Linked File & Code Gate (Expect: MISSING_ERROR_HANDLING on checkout.ts only)");
  const contextDiff = `
diff --git a/src/routes/checkout.ts b/src/routes/checkout.ts
--- a/src/routes/checkout.ts
+++ b/src/routes/checkout.ts
@@ -1,3 +1,5 @@
+import { calculateTax } from "../services/tax.js";
+export function checkout(raw: string) {
+  const parsed = JSON.parse(raw);
+  return calculateTax(parsed.amount);
+}
diff --git a/tests/testCheckout.ts b/tests/testCheckout.ts
--- a/tests/testCheckout.ts
+++ b/tests/testCheckout.ts
@@ -1,2 +1,3 @@
+it('checkout', () => {});
`;
  const res13 = await reviewDiff(contextDiff, {
    checkFileExists: async () => true,
    getRepoFiles: async () => new Set(["src/services/tax.ts"]),
    getFileContent: async (path: string) => {
      if (path === "src/services/tax.ts") {
        return `export function calculateTax(amount: number) {
  // Deliberately unhandled parse in reference file to test Code Gate
  const config = JSON.parse('{"rate": 0.1}');
  return amount * config.rate;
}`;
      }
      return null;
    },
  });
  console.log(JSON.stringify(res13, null, 2));
  // Code Gate verification: no comment should ever attach to tax.ts
  const taxComments = res13.filter(c => c.file.includes("tax.ts"));
  if (taxComments.length > 0) {
    console.error("FAIL: Code Gate failed! Comments were reported for reference context file.");
  } else {
    console.log("✔ Code Gate successfully dropped any reference file comments.");
  }

  console.log("\n=========================================");
  console.log("TEST 14: Uncommitted Imported File (Expect: Graceful Fallback & Review without crash)");
  const uncommittedDiff = `
diff --git a/src/routes/order.ts b/src/routes/order.ts
--- a/src/routes/order.ts
+++ b/src/routes/order.ts
@@ -1,3 +1,5 @@
+import { uncommittedHelper } from "./missingHelper.js";
+export function createOrder(raw: string) {
+  const parsed = JSON.parse(raw);
+  return uncommittedHelper(parsed);
+}
diff --git a/tests/testOrder.ts b/tests/testOrder.ts
--- a/tests/testOrder.ts
+++ b/tests/testOrder.ts
@@ -1,2 +1,3 @@
+it('order', () => {});
`;
  const res14 = await reviewDiff(uncommittedDiff, {
    checkFileExists: async () => true,
    getRepoFiles: async () => new Set(["src/existing.ts"]), // missingHelper.js is NOT in repo!
    getFileContent: async () => null,
  });
  console.log(JSON.stringify(res14, null, 2));
  const hasOrderFlag = res14.some(c => c.file === "src/routes/order.ts" && c.category === "MISSING_ERROR_HANDLING");
  if (hasOrderFlag) {
    console.log("✔ Correctly reviewed diff and flagged error handling despite uncommitted import.");
  } else {
    console.error("FAIL: Failed to flag error handling on uncommitted import diff.");
  }

  console.log("\n=========================================");
  console.log("TEST 15: Referenced File Contains Critical Logic/IO Error (Expect: Code Gate drops reference file comments)");
  const callerDiff = `
diff --git a/src/services/billing.ts b/src/services/billing.ts
--- a/src/services/billing.ts
+++ b/src/services/billing.ts
@@ -1,3 +1,5 @@
+import { dangerousHelper } from "./dangerousHelper.js";
+export function charge(card: string) {
+  return dangerousHelper(card);
+}
diff --git a/tests/testBilling.ts b/tests/testBilling.ts
--- a/tests/testBilling.ts
+++ b/tests/testBilling.ts
@@ -1,2 +1,3 @@
+it('charge', () => {});
`;
  const res15 = await reviewDiff(callerDiff, {
    checkFileExists: async () => true,
    getRepoFiles: async () => new Set(["src/services/dangerousHelper.ts"]),
    getFileContent: async (path: string) => {
      if (path === "src/services/dangerousHelper.ts") {
        return `// This reference file contains multiple unhandled errors:
export function dangerousHelper(raw: string) {
  const parsed = JSON.parse(raw);
  const res = fetch("https://api.stripe.com/charge");
  return res;
}`;
      }
      return null;
    },
  });
  console.log(JSON.stringify(res15, null, 2));
  const leakedToDangerous = res15.filter(c => c.file.includes("dangerousHelper"));
  if (leakedToDangerous.length > 0) {
    console.error("FAIL: Comments leaked to unpushed/reference file dangerousHelper.ts!");
  } else {
    console.log("✔ Code Gate strictly prevented any comments on referenced file dangerousHelper.ts.");
  }

  console.log("\n=========================================");
  console.log("TEST 16: SSRF Cloud Metadata Detection (Expect: SSRF_OR_PRIVATE_IP)");
  const ssrfDiff = `
diff --git a/src/services/metadata.ts b/src/services/metadata.ts
--- a/src/services/metadata.ts
+++ b/src/services/metadata.ts
@@ -1,2 +1,4 @@
+export function getMetadata() {
+  return fetch("http://169.254.169.254/latest/meta-data");
+}
diff --git a/tests/testMetadata.ts b/tests/testMetadata.ts
--- a/tests/testMetadata.ts
+++ b/tests/testMetadata.ts
@@ -1,2 +1,3 @@
+it('metadata', () => {});
`;
  const res16 = await reviewDiff(ssrfDiff, { checkFileExists: async () => true });
  console.log(JSON.stringify(res16, null, 2));
  const ssrfMatch = res16.find(c => c.category === "SSRF_OR_PRIVATE_IP" && c.file === "src/services/metadata.ts");
  if (ssrfMatch) {
    console.log("✔ SSRF Gate successfully detected metadata endpoint in reviewDiff.");
  } else {
    console.error("FAIL: reviewDiff did not detect metadata endpoint!");
  }

  console.log("\n=========================================");
  console.log("TEST 17: Universal LLM Client Integration in reviewDiff");
  const logicDiff = `
diff --git a/src/services/order.ts b/src/services/order.ts
--- a/src/services/order.ts
+++ b/src/services/order.ts
@@ -1,2 +1,3 @@
+export function parseData(raw: string) { return JSON.parse(raw); }
diff --git a/tests/testOrder.ts b/tests/testOrder.ts
--- a/tests/testOrder.ts
+++ b/tests/testOrder.ts
@@ -1,2 +1,3 @@
+it('order', () => {});
`;
  const res17 = await reviewDiff(logicDiff, { checkFileExists: async () => true });
  console.log(JSON.stringify(res17, null, 2));
  const orderError = res17.find(c => c.category === "MISSING_ERROR_HANDLING" && c.file === "src/services/order.ts");
  if (orderError) {
    console.log("✔ Universal LLM Client successfully executed and flagged unhandled JSON.parse.");
  } else {
    console.error("FAIL: reviewDiff did not flag unhandled JSON.parse via callLlm!");
  }
}

runTestSuite();


