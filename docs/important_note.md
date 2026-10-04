# Important Notes & Key Concepts

## 1. Tool Argument Types from LLMs
Even if your tool schema defines parameter types as `type: "number"`, LLMs (especially smaller local models) frequently serialize arguments as strings (e.g., `{'a': '42', 'b': '17'}`).
* **Lesson**: Never assume inputs arrive in their native Python types. Always sanitize and cast (`float()`, `int()`, etc.) inside the tool body, with `try/except` guards.

## 2. Streaming vs. Non-Streaming for Agents
When an agent loop needs to inspect tool calls, set `'stream': False` in the chat payload. Otherwise, the response arrives as chunked newline-delimited JSON (NDJSON), requiring complex manual streaming parsers just to know if a tool was requested.

## 3. Argument Hallucination & Dispatch Safety
Small models often invent undeclared parameters (e.g., passing `{'a': 3, 'b': 4, 'c': 5}` to a function expecting only `a` and `b`).
* **Lesson**: Calling `tool_func(**arguments)` directly will raise `TypeError` and crash the host script. Always wrap tool execution in `try / except Exception as e` and return the error string back to the agent as `role: "tool"` so the model can correct its mistake.

## 4. Tool Pressure & System Instructions
Without a system prompt, models often feel forced to use tools even for unrelated queries (e.g. calling `multiply(0, 1)` when asked for the capital of France).
* **Lesson**: Include a system prompt clarifying that tools should only be used when strictly required.
## 5. Structured Outputs with Local LLMs: Top-Level Array Pitfall
* **Problem**: In Ollama / llama.cpp grammar-constrained decoding, root arrays (`type: "array"`) allow `[` followed immediately by `]` to terminate generation in 2 tokens. Under batch runs or after clean files, small models take this shortcut and return `[]` even when bugs are present.
* **Solution**:
  1. Wrap the schema in a root object (`type: "object"`).
  2. Put a `summary` string and `has_violations: boolean` field *before* the `comments` array. Autoregressive token generation forces the model to evaluate the code first (Schema Chain-of-Thought).
  3. Use `temperature: 0` for deterministic, reproducible code review.

## 6. Test Discovery: 1:1 Unit Matching vs. Multi-Layer Slices
* **Problem**: In real codebases, teams frequently write integration tests (e.g. `notes.routes.test.ts` in `tests/unit/`) that test routes, controllers, and repositories together. A naive test gate looking only for `tests/test<Filename>.ts` or `src/<Filename>.test.ts` fails to find coverage, generating false-positive "missing test" alerts for `notes.repository.ts`.
* **Solution**:
  1. Extract the primary domain stem (`notes` from `notes.repository.ts`).
  2. Search standard test subdirectories (`tests/`, `tests/unit/`, `tests/integration/`) for stem variations (`${stem}.routes.test.ts`, `${stem}.test.ts`).
  3. When checking PR diffs, allow any touched test matching the domain stem to satisfy coverage.

## 7. Multi-Stage Agentic Routing vs. Brittle Regex Heuristics
* **Problem**: In monorepos (e.g. `frontend/`, `backend/`), hardcoded regex paths fail to distinguish business logic from database infrastructure scripts (`migrate.ts`, `pool.ts`, `seed.ts`), and cannot guess whether tests live in `frontend/tests/unit/` or `backend/tests/integration/`.
* **Solution**:
  1. **Stage 1 (LLM Router)**: Pass the list of changed source files and existing repo test files to an architectural LLM call. The model natively categorizes files into `ignored`, `covered`, and `needs_test`.
  2. **Schema Chain-of-Thought**: In coverage schemas, put the `reason` string property *before* the boolean `covers_changes` property. Because token generation is autoregressive, forcing the model to output its analysis first prevents 3B models from prematurely declaring `covers_changes: true`.
  3. **Defense-in-Depth Sanitizers**: Never trust model outputs blindly. Verify that any `test_file` in `covered` actually exists in the available test set. If an LLM hallucinates a non-existent test, programmatically demote the file to `needs_test`.

## 8. Blackboard Pattern & Trusting Existing Repository Tests
* **Problem**: In rigid linear pipelines, modifying a core orchestrator or utility file (e.g. `reviewer.ts`) triggers false-positive "missing test" alerts even when omnibus/integration tests (e.g. `testUltimatePipeline.ts`) already cover it on disk. Furthermore, custom test scripts (using `console.log` and raw assertions instead of `it()` blocks) lose their test titles when comments are stripped, causing false-negative coverage checks.
* **Solution**:
  1. **Blackboard State (`ReviewSession`)**: Store `testedFiles`, `untestedFiles`, `impactResults`, and `flags` in a shared session state. Sub-agents run only when needed and write to this shared state.
  2. **Trust Existing Tests**: If a test file exists on disk and is untouched in the PR, trust that the existing test suite covers the change (zero false positives on refactors and plumbing).
  3. **Multi-Format Title Extractor**: Extract `it()`, `test()`, `describe()`, `console.log("... Testing ...")`, and `// Case ...` comments from raw diffs before passing to the coverage auditor.
  4. **Trust 1:1 Dedicated Test Updates**: When a PR modifies both `src/engine/testDetector.ts` and `tests/testDetector.ts`, their stems match 1:1. Asking a 3B LLM to compare 500-line diffs across 16,000 characters causes context degradation and false rejections. Checking dedicated test equality deterministically (`isDedicatedTestFile`) satisfies coverage without LLM flakiness.

## 9. Evaluation Harnesses for Compound AI Systems
* **Core Principle**: Your evaluation harness must be strictly more deterministic than the system it evaluates, not less.
* **Pitfalls**:
  1. *Semantic Similarity Grading*: Using vector embeddings or LLM-as-a-judge on comment text makes the yardstick fuzzy. If scores change, you cannot tell if the model improved or the evaluator drifted.
  2. *Per-Case Precision Averages*: Clean diffs have 0 expected bugs and 0 output comments, producing `0/0 = NaN`. Precision and Recall must be computed as global macro sums over the entire benchmark.
  3. *Unconstrained Matching*: Without one-to-one consumption tracking, two comments targeting the same line can double-count a single hit and conceal false alarms.
## 10. The Whack-A-Mole Trap & Semantic Generalization
* **The Whack-A-Mole Trap**: If your review bot requires a dedicated few-shot example for every standard library function (e.g. `JSON.parse`, `fs.readFileSync`, `child_process.execSync`), your architecture is brittle. A small 3B model merely imitates surface syntax from examples; it lacks abstract reasoning about operating system I/O boundaries.
* **The Solution**: 
  1. For strict syntax checklists, use deterministic pre-filters (AST/regex) to extract candidate operations before calling the model.
  2. For zero-shot general fallibility analysis, scale to models with true semantic generalization (e.g. 20B–70B parameters). Larger models understand that `execSync` is a fallible system boundary even when the prompt contains zero examples of it.
* **OpenAI / Groq Grammar & Rate-Limit Gotchas**:
  1. *Grammar Token Constraints*: In preview JSON schema engines, strict nested schemas can artificially force models into safe defaults (`has_violations: false`). When providers support it, `response_format: { type: "json_object" }` paired with declarative markdown prompt schemas guarantees valid JSON without constraining internal reasoning heads.
  2. *Self-Healing 429 Backoffs*: Cloud APIs enforce burst TPM/OTPM rate limits. Always inspect the `retry-after` header and back off before failing open.

## 11. Diff Hunk Truncation & Non-Production Scope Filtering
* **The Diff Boundary Blindspot**: Git diff hunks default to 3 lines of context (`-U3`). When code modifications occur inside a deep block whose enclosing structure (`try { ... }` or outer guard) begins more than 3 lines above the diff, the LLM reviewer only sees the modified hunk without the parent scope. This produces confident false positives (e.g. flagging `fetch` as unhandled even when it is wrapped in an outer `try/catch`). Localizing error handlers close to their I/O operations and providing full function scope eliminates diff boundary illusions.
* **Scope Isolation for Tooling**: Development scripts (`scripts/**`, benchmark runners, migrations) are command-line utilities meant to fail-fast on error, not production web services needing graceful recovery and unit test suites. Classifying `scripts/` alongside test files prevents noise on internal tooling.




## 11. Error Bubbling vs. Consumer Boundaries & State Ordering
* **The Layered Architecture Trap**: In clean code, different layers have different error-handling responsibilities:
  - **Suppliers (Repositories, API clients, helpers)**: Their contract is to provide data or reject/throw. Catching errors here creates dead boilerplate (`catch (e) { throw e; }`) or dangerous swallowing (`catch (e) { return null; }`).
  - **Consumers (Route handlers, UI actions, event listeners, background jobs)**: Their contract is to execute actions and manage user/system state. They must catch errors and provide user-facing feedback or HTTP error responses.
* **Key Lessons for Review Bots**:
  1. *Bubbling is an architectural pattern, not a bug*: Never flag unhandled promises in exported supplier functions that return or await the promise.
  2. *Floating Promises are always bugs*: An unhandled, unreturned, un-awaited promise (fire-and-forget) cannot be caught by callers and must always be flagged or wrapped in `.catch()`.
  3. *State Mutation Ordering*: `await` before state mutation is naturally safe because failure halts execution before state is touched. Only flag missing rollbacks when state was mutated *before* the async call (optimistic updates).
  4. *Startup Fail-Fast vs Runtime Paths*: File operations during boot/init should fail fast and crash the process if configuration is missing. Flag unhandled file I/O only in runtime request paths where crashes take down the entire server.
