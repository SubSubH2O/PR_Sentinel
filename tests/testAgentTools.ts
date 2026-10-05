import assert from "node:assert";
import { executeAgentTool, AGENT_TOOLS } from "../src/engine/agent/agentTools.js";

async function runTests() {
  console.log("=== Testing PR Sentinel Agent Tools ===");

  const fakeRepo = new Set([
    "src/services/auth.ts",
    "src/utils/helpers.ts",
    "package.json",
  ]);

  const fakeFiles: Record<string, string> = {
    "src/services/auth.ts": `// Line 1
export function verifyToken(t: string) {
  if (!t) throw new Error("Missing token");
  return true;
}
export function logout() {
  return true;
}`,
    "src/utils/helpers.ts": `export const APP_NAME = "PR_Sentinel";`,
  };

  const context = {
    getRepoFiles: async () => fakeRepo,
    getFileContent: async (p: string) => fakeFiles[p] ?? null,
  };

  // 1. Tool schema verification
  console.log("\n[Test 1] Tool specifications...");
  assert.ok(AGENT_TOOLS.some((t) => t.function.name === "readFile"));
  assert.ok(AGENT_TOOLS.some((t) => t.function.name === "searchRepo"));
  assert.ok(AGENT_TOOLS.some((t) => t.function.name === "submitReview"));
  console.log("  ✓ Passed: Tool schemas correctly configured.");

  // 2. readFile tool tests
  console.log("\n[Test 2] readFile tool execution...");
  
  // Happy path
  const readRes = await executeAgentTool(
    "readFile",
    { path: "src/services/auth.ts", startLine: 2, lineCount: 3 },
    context
  );
  assert.ok(readRes.includes("verifyToken"), "Should contain function snippet");
  assert.ok(readRes.includes("Lines 2-4"), "Should specify correct line range");

  // Non-existent file (should return informative error, not throw)
  const missingRes = await executeAgentTool(
    "readFile",
    { path: "src/services/nonexistent.ts" },
    context
  );
  assert.ok(missingRes.startsWith("Error: File 'src/services/nonexistent.ts' not found"));
  console.log("  ✓ Passed: readFile handles valid paths and non-existent files safely.");

  // 3. searchRepo tool tests
  console.log("\n[Test 3] searchRepo tool execution...");

  // Match found
  const searchRes = await executeAgentTool(
    "searchRepo",
    { query: "verifyToken" },
    context
  );
  assert.ok(searchRes.includes("src/services/auth.ts:2"), "Should return matching file and line");

  // No match
  const noMatchRes = await executeAgentTool(
    "searchRepo",
    { query: "zebraElephant" },
    context
  );
  assert.ok(noMatchRes.includes("No occurrences of 'zebraElephant' found"));

  // Short query guard
  const shortRes = await executeAgentTool(
    "searchRepo",
    { query: "a" },
    context
  );
  assert.ok(shortRes.includes("Error: 'query' must be at least 2 characters"));
  console.log("  ✓ Passed: searchRepo handles queries and edge cases safely.");

  console.log("\nAll Agent Tools tests passed successfully! ✅");
}

runTests().catch((err) => {
  console.error("Test failed:", err);
  process.exit(1);
});
