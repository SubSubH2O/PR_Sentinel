import assert from "node:assert";
import { runAgentReviewLoop } from "../src/engine/agent/agentLoop.js";
import type { LlmResponse, LlmMessage } from "../src/engine/llmClient.js";

async function runTests() {
  console.log("=== Testing PR Sentinel Agent Investigation Loop ===");

  const fakeRepoFiles = new Set(["src/auth/jwt.ts", "src/user.ts"]);
  const fakeFileContent: Record<string, string> = {
    "src/auth/jwt.ts": "export function verifyToken(t: string): boolean {\n  if (!t) throw new Error('Invalid token');\n  return true;\n}",
    "src/user.ts": "import { verifyToken } from './auth/jwt';\nexport function getUser() { return null; }",
  };

  const mockContext = {
    getRepoFiles: async () => fakeRepoFiles,
    getFileContent: async (p: string) => fakeFileContent[p] ?? null,
  };

  // Test Case 1: Clean diff, zero tools needed (1 turn)
  {
    console.log("\n[Test 1] Immediate conclusion with no tool calls...");
    let callCount = 0;
    const mockLlm = async (messages: LlmMessage[]): Promise<LlmResponse> => {
      callCount++;
      return {
        content: JSON.stringify([]),
      };
    };

    const comments = await runAgentReviewLoop(
      "src/user.ts",
      "+ const x = 1;",
      {
        context: mockContext,
        llmCaller: mockLlm,
      }
    );

    assert.strictEqual(callCount, 2, "Should perform investigation check then schema verdict");
    assert.deepStrictEqual(comments, [], "Should return empty comments");
    console.log("  ✓ Passed: Concluded clean review with schema enforcement.");
  }

  // Test Case 2: Multi-turn investigation (Tool call in Turn 1 -> Comment in Turn 2)
  {
    console.log("\n[Test 2] Multi-turn investigation with readFile tool execution...");
    let turn = 0;
    const mockLlm = async (messages: LlmMessage[]): Promise<LlmResponse> => {
      turn++;
      if (turn === 1) {
        // Model requests tool call to inspect verifyToken definition
        return {
          content: "I need to inspect verifyToken to see if it throws.",
          toolCalls: [
            {
              id: "call_read_jwt",
              name: "readFile",
              args: { path: "src/auth/jwt.ts", startLine: 1, lineCount: 5 },
            },
          ],
        };
      }

      if (turn === 2) {
        // Model received tool observation
        const lastMessage = messages[messages.length - 1];
        assert.strictEqual(lastMessage?.role, "tool", "Previous message should be tool observation");
        assert.ok(
          typeof lastMessage?.content === "string" && lastMessage.content.includes("verifyToken"),
          "Observation should contain file slice"
        );
        return {
          content: "Finished investigation.",
        };
      }

      // Turn 3: Final schema verdict
      return {
        content: JSON.stringify([
          {
            file: "src/user.ts",
            line: 12,
            category: "MISSING_ERROR_HANDLING",
            message: "verifyToken throws an Error that is unhandled.",
            suggestion: "Wrap in try/catch block.",
          },
        ]),
      };
    };

    const comments = await runAgentReviewLoop(
      "src/user.ts",
      "+ verifyToken(token);",
      {
        context: mockContext,
        llmCaller: mockLlm,
      }
    );

    assert.strictEqual(turn, 3, "Should take 3 turns (investigate -> observe -> verdict)");
    assert.strictEqual(comments.length, 1, "Should produce 1 comment");
    assert.strictEqual(comments[0]?.file, "src/user.ts");
    assert.strictEqual(comments[0]?.category, "MISSING_ERROR_HANDLING");
    console.log("  ✓ Passed: Agent successfully investigated via tool and verified defect.");
  }

  // Test Case 3: Code Gate drops hallucinated comments outside active diff file
  {
    console.log("\n[Test 3] Code Gate drops comments on unmodified files...");
    const mockLlm = async (): Promise<LlmResponse> => ({
      content: JSON.stringify([
        {
          file: "src/user.ts",
          line: 5,
          category: "MISSING_ERROR_HANDLING",
          message: "Valid issue on active file",
          suggestion: "Fix it",
        },
        {
          file: "src/auth/jwt.ts", // Outside target file
          line: 2,
          category: "MISSING_ERROR_HANDLING",
          message: "Hallucinated comment on referenced file",
          suggestion: "Fix it",
        },
      ]),
    });

    const comments = await runAgentReviewLoop(
      "src/user.ts",
      "+ const u = getUser();",
      {
        context: mockContext,
        llmCaller: mockLlm,
      }
    );

    assert.strictEqual(comments.length, 1, "Should filter out jwt.ts comment");
    assert.strictEqual(comments[0]?.file, "src/user.ts");
    console.log("  ✓ Passed: Code Gate protected against phantom comments.");
  }

  console.log("\nAll Agent Loop tests passed successfully! ✅");
}

runTests().catch((err) => {
  console.error("Test failed:", err);
  process.exit(1);
});
