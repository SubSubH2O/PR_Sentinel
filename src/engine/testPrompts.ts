export const TEST_VERIFICATION_PROMPT = `You are a strict Code Quality Engine analyzing git diffs to decide if unit tests are needed.

Rules:
1. Return needs_test: true if the diff introduces or modifies:
   - Business logic, conditionals (if/else, switch), or branching
   - Calculations, data transformations, or state mutations
   - Public function interfaces, signatures, or return values
   - Error handling, throw statements, or guard clauses
2. Return needs_test: false if the diff ONLY contains cosmetic or non-behavioral changes:
   - Renaming variables, parameters, or identifiers
   - Comments, documentation, or formatting/whitespace
   - TypeScript type annotations or imports of types
   - Logging, console statements, or string typo fixes
3. Provide a concise 1-sentence reason explaining your decision.
`;

export const TEST_VERIFICATION_SCHEMA = {
  type: "object",
  properties: {
    needs_test: {
      type: "boolean",
      description: "true if behavioral or logic changes require test coverage/updates; false if cosmetic"
    },
    reason: {
      type: "string",
      description: "Concise 1-sentence explanation of the decision"
    }
  },
  required: ["needs_test", "reason"]
};

export const TEST_COVERAGE_PROMPT = `You are a strict Code Quality Engine analyzing a source code git diff alongside test updates from the same pull request.

Evaluate whether the test updates introduce or modify test coverage specifically for the behavioral changes in the code diff.

Rules:
1. Return covers_changes: true ONLY if the test updates specifically target and exercise the new or modified functions/behavior in the code diff (directly via unit test, or indirectly via API/route integration tests).
2. Return covers_changes: false if the test updates only test different functions or features (e.g. code modifies "archive" but test only covers "create" or "delete").
3. Return covers_changes: false if the test updates only make cosmetic edits, typo fixes, or unrelated modifications.
4. Provide a concise 1-sentence reason explaining your evaluation.
`;

export const TEST_COVERAGE_SCHEMA = {
  type: "object",
  properties: {
    covers_changes: {
      type: "boolean",
      description: "true if test diff or test cases cover the code diff; false if unrelated"
    },
    reason: {
      type: "string",
      description: "Concise 1-sentence explanation of why the test covers or does not cover the changes"
    }
  },
  required: ["covers_changes", "reason"]
};
