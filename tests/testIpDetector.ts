import assert from "node:assert";
import { isTestOrMockFile, detectSsrfAndPrivateIps } from "../src/engine/ipDetector.js";
import type { FileDiffChunk } from "../src/engine/diffCleaner.js";

console.log("=========================================");
console.log("RUNNING SSRF & PRIVATE IP DETECTOR TESTS");
console.log("=========================================");

// 1. isTestOrMockFile
console.log("1. Testing isTestOrMockFile()...");
assert.strictEqual(isTestOrMockFile("tests/testIpDetector.ts"), true);
assert.strictEqual(isTestOrMockFile("src/service.test.ts"), true);
assert.strictEqual(isTestOrMockFile("src/service.spec.ts"), true);
assert.strictEqual(isTestOrMockFile("src/__tests__/app.ts"), true);
assert.strictEqual(isTestOrMockFile("tests/mocks/http.ts"), true);
assert.strictEqual(isTestOrMockFile("src/engine/reviewer.ts"), false);
assert.strictEqual(isTestOrMockFile("src/services/payment.ts"), false);
console.log("   ✔ isTestOrMockFile passed.");

// 2. Cloud metadata IP detection (169.254.169.254)
console.log("2. Testing cloud metadata IP detection...");
const metadataDiff: FileDiffChunk[] = [
  {
    file: "src/cloud/aws.ts",
    rawDiff: `diff --git a/src/cloud/aws.ts b/src/cloud/aws.ts
--- a/src/cloud/aws.ts
+++ b/src/cloud/aws.ts
@@ -1,3 +1,5 @@
+const METADATA_IP = "http://169.254.169.254/latest/meta-data/";
+await fetch(METADATA_IP);
`
  }
];
const metadataComments = detectSsrfAndPrivateIps(metadataDiff);
assert.strictEqual(metadataComments.length, 1);
assert.strictEqual(metadataComments[0]?.category, "SSRF_OR_PRIVATE_IP");
assert.ok(metadataComments[0]?.message.includes("[CRITICAL]"));
assert.strictEqual(metadataComments[0]?.line, 1);
console.log("   ✔ Cloud metadata IP detected with CRITICAL severity.");

// 3. Cloud metadata hostname detection (metadata.google.internal)
console.log("3. Testing cloud metadata hostname detection...");
const gcpDiff: FileDiffChunk[] = [
  {
    file: "src/cloud/gcp.ts",
    rawDiff: `diff --git a/src/cloud/gcp.ts b/src/cloud/gcp.ts
--- a/src/cloud/gcp.ts
+++ b/src/cloud/gcp.ts
@@ -1,3 +1,4 @@
+const tokenUrl = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token";
`
  }
];
const gcpComments = detectSsrfAndPrivateIps(gcpDiff);
assert.strictEqual(gcpComments.length, 1);
assert.strictEqual(gcpComments[0]?.category, "SSRF_OR_PRIVATE_IP");
assert.ok(gcpComments[0]?.message.includes("[CRITICAL]"));
console.log("   ✔ GCP metadata hostname detected with CRITICAL severity.");

// 4. RFC 1918 Private IP detection
console.log("4. Testing RFC 1918 Private IP detection...");
const privateIpDiff: FileDiffChunk[] = [
  {
    file: "src/db/connect.ts",
    rawDiff: `diff --git a/src/db/connect.ts b/src/db/connect.ts
--- a/src/db/connect.ts
+++ b/src/db/connect.ts
@@ -1,3 +1,6 @@
+const db1 = "http://10.0.1.25:5432";
+const db2 = "http://172.16.5.10:27017";
+const db3 = "http://192.168.1.100:6379";
`
  }
];
const privateComments = detectSsrfAndPrivateIps(privateIpDiff);
assert.strictEqual(privateComments.length, 3);
assert.ok(privateComments.every(c => c.category === "SSRF_OR_PRIVATE_IP" && c.message.includes("[HIGH]")));
console.log("   ✔ Private subnets detected with HIGH severity.");

// 5. Loopback in production code
console.log("5. Testing loopback in production code...");
const loopbackDiff: FileDiffChunk[] = [
  {
    file: "src/api/client.ts",
    rawDiff: `diff --git a/src/api/client.ts b/src/api/client.ts
--- a/src/api/client.ts
+++ b/src/api/client.ts
@@ -1,3 +1,5 @@
+const devServer = "http://localhost:8080";
+const fallback = "http://127.0.0.1:3000";
`
  }
];
const loopbackComments = detectSsrfAndPrivateIps(loopbackDiff);
assert.strictEqual(loopbackComments.length, 2);
assert.ok(loopbackComments.every(c => c.category === "SSRF_OR_PRIVATE_IP" && c.message.includes("[WARNING]")));
console.log("   ✔ Loopback in production code flagged with WARNING.");

// 6. Test files should ignore loopback and private IPs
console.log("6. Testing exclusion of test/mock files...");
const testFileDiff: FileDiffChunk[] = [
  {
    file: "tests/api/client.test.ts",
    rawDiff: `diff --git a/tests/api/client.test.ts b/tests/api/client.test.ts
--- a/tests/api/client.test.ts
+++ b/tests/api/client.test.ts
@@ -1,3 +1,5 @@
+const mockUrl = "http://localhost:3000";
+const mockIp = "http://127.0.0.1:8080";
`
  }
];
const testComments = detectSsrfAndPrivateIps(testFileDiff);
assert.strictEqual(testComments.length, 0);
console.log("   ✔ Test files correctly ignored.");

// 7. Safe public URLs, public IPs, and netmasks
console.log("7. Testing safe URLs, public IPs, and netmasks...");
const safeDiff: FileDiffChunk[] = [
  {
    file: "src/utils/network.ts",
    rawDiff: `diff --git a/src/utils/network.ts b/src/utils/network.ts
--- a/src/utils/network.ts
+++ b/src/utils/network.ts
@@ -1,3 +1,6 @@
+const dnsResolver = "8.8.8.8";
+const mask = "255.255.255.0";
+const githubApi = "https://api.github.com";
`
  }
];
const safeComments = detectSsrfAndPrivateIps(safeDiff);
assert.strictEqual(safeComments.length, 0);
console.log("   ✔ Public IPs and netmasks ignored.");

console.log("\n=========================================");
console.log("ALL SSRF & PRIVATE IP DETECTOR TESTS PASSED");
console.log("=========================================");
