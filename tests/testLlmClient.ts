import assert from "node:assert";
import { callLlm } from "../src/engine/llmClient.js";

console.log("=========================================");
console.log("RUNNING LLM CLIENT UNIT TESTS");
console.log("=========================================");

async function runTests() {
  const originalUrl = process.env.LLM_BASE_URL;
  const originalModel = process.env.LLM_MODEL;

  // 1. Fail-fast when LLM_BASE_URL is missing
  console.log("1. Testing missing LLM_BASE_URL error...");
  delete process.env.LLM_BASE_URL;
  process.env.LLM_MODEL = "test-model";
  await assert.rejects(
    async () => {
      await callLlm([{ role: "user", content: "test" }]);
    },
    (err: Error) => {
      return err.message.includes("[Config Error] LLM_BASE_URL is not configured");
    },
    "Should throw config error when LLM_BASE_URL is missing"
  );
  console.log("   ✔ Throws explicit error for missing LLM_BASE_URL.");

  // 2. Fail-fast when LLM_MODEL is missing
  console.log("2. Testing missing LLM_MODEL error...");
  process.env.LLM_BASE_URL = "https://api.test.com/v1";
  delete process.env.LLM_MODEL;
  await assert.rejects(
    async () => {
      await callLlm([{ role: "user", content: "test" }]);
    },
    (err: Error) => {
      return err.message.includes("[Config Error] LLM_MODEL is not configured");
    },
    "Should throw config error when LLM_MODEL is missing"
  );
  console.log("   ✔ Throws explicit error for missing LLM_MODEL.");

  // Restore env
  if (originalUrl) process.env.LLM_BASE_URL = originalUrl;
  if (originalModel) process.env.LLM_MODEL = originalModel;

  console.log("\n=========================================");
  console.log("ALL LLM CLIENT UNIT TESTS PASSED");
  console.log("=========================================");
}

runTests().catch((err) => {
  console.error("Test failed:", err);
  process.exit(1);
});
