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
