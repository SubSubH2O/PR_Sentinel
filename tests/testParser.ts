import assert from "node:assert";
import { parseReviewResponse } from "../src/engine/parser.js";

console.log("=========================================");
console.log("RUNNING REVIEW PARSER UNIT TESTS");
console.log("=========================================");

function runTests() {
  // 1. Clean valid JSON object with violations
  console.log("1. Testing valid review response with violations...");
  const validJson = JSON.stringify({
    has_violations: true,
    comments: [
      {
        file: "src/utils.ts",
        line: 42,
        category: "MISSING_ERROR_HANDLING",
        message: "Unhandled JSON.parse call",
        suggestion: "Wrap in try/catch",
      },
    ],
  });
  const comments1 = parseReviewResponse(validJson);
  assert.strictEqual(comments1.length, 1);
  assert.strictEqual(comments1[0].file, "src/utils.ts");
  assert.strictEqual(comments1[0].line, 42);
  assert.strictEqual(comments1[0].category, "MISSING_ERROR_HANDLING");
  assert.strictEqual(comments1[0].message, "Unhandled JSON.parse call");
  assert.strictEqual(comments1[0].suggestion, "Wrap in try/catch");
  console.log("   ✔ Correctly parsed standard schema object.");

  // 2. Clean pass with has_violations: false
  console.log("2. Testing clean pass with has_violations: false...");
  const cleanJson = JSON.stringify({
    has_violations: false,
    comments: [],
  });
  const comments2 = parseReviewResponse(cleanJson);
  assert.deepStrictEqual(comments2, []);
  console.log("   ✔ Returns empty array when has_violations is false.");

  // 3. Markdown code fence wrapping (```json ... ```)
  console.log("3. Testing markdown fenced JSON block...");
  const fenced = "```json\n" + validJson + "\n```";
  const comments3 = parseReviewResponse(fenced);
  assert.strictEqual(comments3.length, 1);
  assert.strictEqual(comments3[0].category, "MISSING_ERROR_HANDLING");
  console.log("   ✔ Strips markdown code fences successfully.");

  // 4. Raw array response fallback
  console.log("4. Testing direct JSON array format...");
  const arrayJson = JSON.stringify([
    {
      file: "src/index.ts",
      line: 10,
      category: "MISSING_ERROR_HANDLING",
      message: "Direct array comment",
    },
  ]);
  const comments4 = parseReviewResponse(arrayJson);
  assert.strictEqual(comments4.length, 1);
  assert.strictEqual(comments4[0].file, "src/index.ts");
  console.log("   ✔ Handles direct array comments.");

  // 5. Normalization of legacy / alternate field names
  console.log("5. Testing alternate field name normalization...");
  const alternateFieldsJson = JSON.stringify({
    has_violations: true,
    comments: [
      {
        file_path: "src/legacy.ts",
        line_number: 99,
        category: "UNCAUGHT_EXCEPTION",
        description: "Legacy description text",
        suggested_fix: "Legacy suggested fix",
      },
    ],
  });
  const comments5 = parseReviewResponse(alternateFieldsJson);
  assert.strictEqual(comments5.length, 1);
  assert.strictEqual(comments5[0].file, "src/legacy.ts");
  assert.strictEqual(comments5[0].line, 99);
  assert.strictEqual(comments5[0].message, "Legacy description text");
  assert.strictEqual(comments5[0].suggestion, "Legacy suggested fix");
  console.log("   ✔ Normalizes file_path, line_number, description, and suggested_fix.");

  // 6. Graceful failure on malformed / broken JSON
  console.log("6. Testing malformed JSON recovery...");
  const malformed = '{"has_violations": true, "comments": [{"line": ';
  const comments6 = parseReviewResponse(malformed);
  assert.deepStrictEqual(comments6, []);
  console.log("   ✔ Safely returns empty array on malformed JSON without crashing.");

  // 7. Non-JSON conversational text
  console.log("7. Testing conversational non-JSON text...");
  const textOnly = "I reviewed the code and found no issues. Great job!";
  const comments7 = parseReviewResponse(textOnly);
  assert.deepStrictEqual(comments7, []);
  console.log("   ✔ Safely returns empty array for plain text.");

  // 8. Empty string input
  console.log("8. Testing empty input...");
  const comments8 = parseReviewResponse("");
  assert.deepStrictEqual(comments8, []);
  console.log("   ✔ Safely returns empty array for empty string.");

  console.log("\nAll parser tests passed successfully! ✨\n");
}

runTests();
