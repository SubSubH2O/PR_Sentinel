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

async function runTestSuite() {
  console.log("=========================================");
  console.log("TEST 1: Stripe Secret Key (Expect: SECRET_LEAK)");
  const res1 = await reviewDiff(badSecretDiff);
  console.log(JSON.stringify(res1, null, 2));

  console.log("\n=========================================");
  console.log("TEST 2: Safe process.env (Expect: [])");
  const res2 = await reviewDiff(safeEnvVarDiff);
  console.log(JSON.stringify(res2, null, 2));

  console.log("\n=========================================");
  console.log("TEST 3: GitHub Token Leak (Expect: SECRET_LEAK)");
  const res3 = await reviewDiff(githubTokenDiff);
  console.log(JSON.stringify(res3, null, 2));

  console.log("\n=========================================");
  console.log("TEST 4: Clean Math (Expect: [])");
  const res4 = await reviewDiff(cleanMathDiff);
  console.log(JSON.stringify(res4, null, 2));

  console.log("\n=========================================");
  console.log("TEST 5: Unguarded JSON.parse (Expect: MISSING_ERROR_HANDLING)");
  const res5 = await reviewDiff(syncJsonParseDiff);
  console.log(JSON.stringify(res5, null, 2));

  console.log("\n=========================================");
  console.log("TEST 6: Handled try/catch (Expect: [])");
  const res6 = await reviewDiff(handledIoDiff);
  console.log(JSON.stringify(res6, null, 2));

  console.log("\n=========================================");
  console.log("TEST 7: Commented-out JSON.parse (Expect: [])");
  const res7 = await reviewDiff(commentedParseDiff);
  console.log(JSON.stringify(res7, null, 2));

  console.log("\n=========================================");
  console.log("TEST 8: Commented-out Secret (Expect: SECRET_LEAK)");
  const res8 = await reviewDiff(commentedSecretDiff);
  console.log(JSON.stringify(res8, null, 2));
}

runTestSuite();
