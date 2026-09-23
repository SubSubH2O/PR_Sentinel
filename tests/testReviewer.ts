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
}

runTestSuite();
