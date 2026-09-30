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

export const TEST_COVERAGE_PROMPT = `You are a Code Quality Engine analyzing a source code git diff alongside test updates from the same pull request.

Evaluate whether the test updates introduce or modify test coverage for the behavioral changes in the code diff.

Rules:
1. Return covers_changes: true if the test updates target the relevant feature or logic in the code diff (directly via unit test, or indirectly via API/route integration tests, e.g. tests for "gets notes" covers getNotes repository/service logic).
2. Return covers_changes: false if the test updates only test completely different features (e.g. code modifies "archive" but test only covers "create" or "delete").
3. Return covers_changes: false if the test updates only make cosmetic edits or unrelated modifications.
4. Provide a concise 1-sentence reason explaining your evaluation.
`;

export const TEST_COVERAGE_SCHEMA = {
  type: "object",
  properties: {
    reason: {
      type: "string",
      description: "Analyze what functions or features changed, and whether the test covers that feature"
    },
    covers_changes: {
      type: "boolean",
      description: "true if test diff or test cases cover the modified feature or logic; false if tests are for completely different features"
    }
  },
  required: ["reason", "covers_changes"]
};

export const FILE_ROUTER_PROMPT = `You are a strict Architectural File Router analyzing changed files in a pull request against available test files across the repository.

Task:
Categorize each changed non-test file into EXACTLY ONE of three buckets (ignored, covered, or needs_test). Each file must appear only once.

1. "ignored": Files that do NOT require unit tests:
   - Database migrations, seeds, seeders, or database connection pool setup (e.g. migrate.ts, seed.ts, pool.ts)
   - Configuration files, build configs, dotfiles, docker files
   - Server entrypoints (server.ts, index.ts, app.ts, main.ts)
   - Type definitions (.d.ts), interfaces, schemas, prompt definitions
   - Markdown, documentation, JSON data
   NOTE: Do NOT ignore frontend components (Header.tsx) or business logic/API files.

2. "covered": Business logic or UI files that have a matching test file in the AVAILABLE TEST FILES list:
   - CRITICAL: "test_file" MUST BE ONE OF THE EXACT PATHS LISTED IN "AVAILABLE TEST FILES ACROSS REPOSITORY".
   - If a test file with a matching name or stem exists in AVAILABLE TEST FILES (e.g. tests/testDetector.ts for src/engine/testDetector.ts, tests/testReviewer.ts or testUltimatePipeline.ts for src/engine/reviewer.ts), it MUST be placed in "covered", NEVER in "needs_test" or "ignored".
   - NEVER invent or make up a test file path that is not in the AVAILABLE TEST FILES list.
   - Recognize integration tests (e.g. backend/tests/integration/notes.routes.test.ts covers notes routes/controllers/repositories/API).
   - Recognize pipeline, e2e, and omnibus test suites (e.g. testUltimatePipeline.ts, app.test.ts, e2e.test.ts) as covering core pipeline/reviewer engines (e.g. src/engine/reviewer.ts).

3. "needs_test": Business logic, utilities, services, or UI components that have NO matching test file in the AVAILABLE TEST FILES list:
   - If no matching test file exists in the AVAILABLE TEST FILES list, the file MUST be placed in "needs_test", NOT "covered".
   - Set "suggested_test" to a realistic path following the project's folder conventions (e.g. for frontend/src/components/Header.tsx, suggest frontend/tests/unit/Header.test.tsx).

CRITICAL RULE FOR ALL OUTPUTS:
- In ALL lists (ignored, covered, needs_test), the "file" field MUST be the EXACT path of the changed file from CHANGED FILES IN PR (e.g. "src/services/billing.ts").
- NEVER put a test path into the "file" field. Test paths only belong in "test_file" or "suggested_test".
`;

export const FILE_ROUTER_SCHEMA = {
  type: "object",
  properties: {
    ignored: {
      type: "array",
      items: {
        type: "object",
        properties: {
          file: {
            type: "string",
            description: "The exact changed file path from CHANGED FILES IN PR"
          },
          reason: { type: "string" }
        },
        required: ["file", "reason"]
      }
    },
    covered: {
      type: "array",
      items: {
        type: "object",
        properties: {
          file: {
            type: "string",
            description: "The exact changed file path from CHANGED FILES IN PR"
          },
          test_file: {
            type: "string",
            description: "The matching test file path from AVAILABLE TEST FILES"
          }
        },
        required: ["file", "test_file"]
      }
    },
    needs_test: {
      type: "array",
      items: {
        type: "object",
        properties: {
          file: {
            type: "string",
            description: "The exact changed file path from CHANGED FILES IN PR that lacks test coverage"
          },
          suggested_test: {
            type: "string",
            description: "The suggested path where the test file should be created"
          }
        },
        required: ["file", "suggested_test"]
      }
    }
  },
  required: ["ignored", "covered", "needs_test"]
};
