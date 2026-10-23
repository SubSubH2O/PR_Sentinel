# Architecture & Technical Decision Log

## ADR-001: Choice of Primary Language — TypeScript / Node.js
* **Date**: 2026-09-19
* **Decision**: Use TypeScript on Node.js as the primary language and runtime for PR Sentinel.
* **Alternatives Considered**: Python.
* **Rationale**:
  - TypeScript provides static typing, reducing runtime bugs in complex webhook payloads and data structures.
  - First-class support for GitHub's Octokit SDK and Node-based webhook ecosystems.
  - Enables shared language and type definitions between backend services and any future dashboard frontend.
* **Trade-offs**: AI and vector database libraries are slightly more nascent/fragmented in the JS ecosystem compared to Python, but official SDKs exist for all major LLMs and vector stores.

---

## ADR-002: Choice of Secret Detection Engine — Gitleaks Pipe
* **Date**: 2026-09-20
* **Decision**: Adopt Gitleaks CLI via in-memory child process stdin piping (`gitleaks detect --pipe -f json -r -`) as a Fail-Fast pre-scan gate before LLM invocation.
* **Alternatives Considered**: 
  1. Pure LLM Secret Detection (rejected: high false-positive rate on public URLs, token cost, model guessing).
  2. Custom TypeScript Regex Scanner (rejected: high maintenance burden to keep up with 160+ industry token formats and lack of Shannon entropy detection).
* **Rationale**:
  - Gitleaks is the industry standard Go binary with 160+ battle-tested secret signatures and entropy analysis.
  - Using `--pipe` mode allows 100% in-memory scanning (under 30ms) without writing temporary files to disk.
  - Enables the **Fail-Fast Pattern**: if Gitleaks detects a critical credential leak, PR Sentinel blocks the PR immediately, saving 100% of LLM inference latency and token costs.
* **Trade-offs**: Requires the `gitleaks` binary on the host environment (installed via Homebrew locally and via `Dockerfile` in production containers).

---

## ADR-003: Webhook Receiver Architecture & HMAC SHA-256 Verification
* **Date**: 2026-09-21
* **Decision**: Implement a headless Express.js webhook receiver using raw body byte buffering for timing-safe HMAC SHA-256 signature verification (`crypto.timingSafeEqual`), Octokit for GitHub REST operations, and smee.io for local tunneling.
* **Alternatives Considered**: 
  1. Next.js / Serverless API routes (rejected: excessive overhead for a headless background worker).
  2. ngrok (rejected: requires account signup and temporary authtokens; smee.io is GitHub's official free webhook delivery proxy).
* **Rationale**:
  - Express is lightweight and provides the `express.json({ verify })` hook to retain unparsed raw byte buffers before JSON deserialization, preventing whitespace-induced hash mismatches.
  - Constant-time verification (`crypto.timingSafeEqual`) prevents timing attack vulnerabilities on the secret handshake.
  - Smee.io provides zero-configuration webhook tunneling during local development.

---

## ADR-004: Hybrid Static Pre-Filter & Semantic LLM Verification for Missing Test Detection
* **Date**: 2026-09-23
* **Decision**: Implement a two-stage hybrid detector for missing test coverage:
  1. **Stage 1 (Static Pre-Filter & Repository Check)**: Identify logic files in `src/`, generate candidate test paths (`tests/test<Name>.ts`, `tests/<name>.test.ts`, colocated `<name>.test.ts`), and verify presence in PR diff or repository branch (`repos.getContent`).
  2. **Stage 2 (Targeted LLM Semantic Verification)**: When a matching test file already exists in the repo but was untouched in the PR diff, invoke a micro-prompt on the cleaned diff hunk with `qwen2.5-coder:3b` to distinguish real behavioral changes from cosmetic renames/comments.
* **Alternatives Considered**:
  1. *Pure LLM Prompting on full diff* (rejected: token waste, hallucinated false alarms on repository structure and file layout).
  2. *AST-only Function Tracking* (rejected: requires fetching two full source files from GitHub base and head branches, fails to parse isolated diff hunks, and adds heavy AST traversal complexity).
  3. *Strict Rule: Every logic modification must touch tests* (rejected: causes frequent false alarms on comment edits, formatting, and variable renames).
* **Rationale**:
  - Leverages fast deterministic heuristics (<1ms) for file layout matching and dependency-injected file checking.
  - Automatically bypasses LLM inference for pure comment/whitespace changes via `cleanDiffForModel`.
  - Targeted LLM invocation uses ~40 tokens and ~150ms only when an untouched test needs behavioral disambiguation, delivering zero false positives on variable renames.
---

## ADR-005: Deterministic Context Enrichment with In-Memory Slicing & Defense-in-Depth Code Gate
* **Date**: 2026-09-24
* **Decision**: Implement a 5-stage deterministic context enrichment engine for cross-file awareness during code review:
  1. **Import & Symbol Extraction**: Parse added/modified diff lines via regex (`extractLocalImportsWithSymbols`) to identify local relative imports (`./`, `../`) and imported symbol names across ESM and CJS.
  2. **Single-Call Tree Resolution**: Fetch the repository file tree once per PR commit (`git.getTree({ recursive: "1" })`) into an in-memory `Set<string>`. Resolve relative paths and extension quirks (`.ts`, `.tsx`, `.js`, `/index.ts`, TS ESM `.js` imports) locally with 0 additional network calls.
  3. **Ponytail Token Budget & Circuit Breaker**: Cap referenced files at a maximum of 5 per PR.
  4. **Smart In-Memory Windowing**: If a referenced file is ≤ 150 lines, send the full file text to provide complete types and signatures. If > 150 lines, search for the imported symbol names and slice a 50-line window around each occurrence.
  5. **Defense-in-Depth Code Gate**: Enforce read-only rules in prompt instructions, and deterministically filter review output in Node (`comments.filter(c => c.file === chunk.file)`), guaranteeing that no review comments are ever posted on reference files outside the diff.
* **Alternatives Considered**:
  1. *Vector RAG (Embeddings + Cosine Similarity)*: Rejected. Code references are explicit and deterministic; vector search is fuzzy, incurs vector DB overhead, and can retrieve irrelevant code.
  2. *Full AST Compiler Parsing (@babel/parser or ts-morph)*: Rejected. Adds heavy external dependencies and brittle multi-file compilation setups. Slicing with symbol-window regex handles 99% of cases with zero runtime dependencies.
  3. *Uncapped File Fetching*: Rejected. Pathological PRs with barrel files could flood local LLM context windows and exhaust GitHub API rate limits.
* **Rationale**:
  - Delivers accurate cross-file understanding to local LLMs with minimal latency and zero extra dependencies.
  - The deterministic Code Gate prevents hallucinated comments on unmodified files.

---

## ADR-006: Deterministic Static IP & SSRF Verification Gate
* **Date**: 2026-09-25
* **Decision**: Introduce an in-memory, deterministic pre-LLM security gate to detect hardcoded private subnets, cloud metadata targets, and development loopback addresses in added diff lines using candidate regex extraction paired with `ipaddr.js` range validation.
* **Alternatives Considered**:
  1. *LLM-based SSRF Prompting*: Rejected due to token cost, potential model hallucinations/omissions, and non-deterministic behavior on IP literals.
  2. *Runtime DNS Resolution (`node:dns`)*: Rejected because the PR bot runs in isolated network environments (cannot resolve internal enterprise DNS, risks lookup timeouts, and leaks hostnames to public DNS).
  3. *Pure Regex Pattern Matching*: Rejected due to high false positives on semantic version strings (e.g. `1.2.3.4`), broadcast addresses (`0.0.0.0`), and subnet masks (`255.255.255.0`).
* **Rationale**:
  - `ipaddr.js` provides reliable range categorization (`linkLocal` for AWS/GCP metadata `169.254.x.x`, `private` for RFC 1918, `loopback` for 127.x.x.x).
  - Categorizes severity by risk: Cloud Metadata as `CRITICAL`, RFC 1918 Private Subnets as `HIGH`, and Loopback in production code as `WARNING`.
  - Automatically skips test files (`*.test.ts`, `*.spec.ts`, `__tests__/*`) and stripped comments, preventing alert fatigue.
  - In-memory execution takes <1ms and consumes zero LLM tokens.

---

## ADR-007: Universal OpenAI-Compatible LLM Abstraction Layer
* **Date**: 2026-09-25
* **Decision**: Adopt the standard OpenAI `/v1/chat/completions` REST wire format as the unified abstraction layer (`src/engine/llmClient.ts`) across all AI-driven review gates, replacing direct proprietary Ollama `/api/chat` endpoints.
* **Alternatives Considered**:
  1. *LangChain / LlamaIndex*: Rejected (heavyweight dependencies, hundreds of transitive packages, prone to breaking changes and vendor churn).
  2. *Official SDKs (@google/genai, openai)*: Rejected (multiple SDK packages to maintain; standard `fetch` with `/v1/chat/completions` covers Ollama, OpenAI, Gemini, Groq, and DeepSeek in <50 lines of code).
* **Rationale**:
  - Ollama natively exposes an OpenAI-compatible endpoint at `/v1/chat/completions` supporting structured JSON schema validation.
  - Allows self-hosters to switch between local execution (`http://localhost:11434/v1`) and cloud APIs (`https://api.openai.com/v1`, Google Gemini) simply by modifying environment variables (`LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`) with 0 code changes.
  - Deduplicates raw `fetch` error handling across the reviewer and test detector engines.

---

## ADR-008: Multi-Layer & Integration Test Matching via Domain Stem Expansion
* **Date**: 2026-09-30
* **Decision**: Expand the Missing Test Gate (`testDetector.ts`) from strict 1:1 filename matching to support domain stems and standard test subdirectories (`tests/unit/`, `tests/integration/`, `tests/e2e/`).
* **Alternatives Considered**:
  1. *Prompt LLM with entire repository file tree* (rejected: high latency, token bloat on large codebases, non-deterministic).
  2. *AST import graph tracing* (rejected: heavy dependency graph parsing, brittle across mock layers and dynamic imports).
  3. *Strict 1:1 unit test enforcement only* (rejected: violates modern practices where integration tests e.g. `notes.routes.test.ts` test routes, controllers, and repositories together).
* **Rationale**:
  - Deterministically extracts the domain stem (e.g. `notes` from `notes.repository.ts`).
  - Automatically matches compound test filenames (e.g. `tests/unit/notes.routes.test.ts`) both when modified in PR diffs and when existing on disk in `tests/`, `tests/unit/`, or `tests/integration/`.
  - Preserves the Fail-Fast static check: in-memory string matching takes <1ms without LLM overhead.

---

## ADR-009: Semantic Test Coverage Verification via Title Extraction & Targeted LLM Prompting
* **Date**: 2026-09-30
* **Decision**: Add a semantic coverage verification stage to the Missing Test Gate when test files are modified in a PR:
  1. **Behavioral Filter**: Check if the code diff is behavioral vs cosmetic; bypass if cosmetic.
  2. **Token-Efficient Title Extractor**: Parse `it(...)`, `test(...)`, and `describe(...)` titles from non-deleted diff lines, falling back to cleaned diff hunks if none found.
  3. **Strict Coverage Verification**: Prompt the LLM with `TEST_COVERAGE_SCHEMA` to verify whether the test updates specifically target and exercise the modified code, rejecting PRs where touched tests are unrelated to the code changes.
  4. **In-Memory GitHub Tree Cache**: Replace sequential per-candidate `octokit.rest.repos.getContent` checks with single `git.getTree` in-memory `Set.has()`, reducing API network requests from $O(N)$ to 0.
* **Alternatives Considered**:
  1. *Blind acceptance of any touched test matching the domain stem* (rejected: developers could modify unrelated test lines or comments to bypass test gates).
  2. *Passing full raw test files to LLM* (rejected: token-heavy and expensive for large test files).
* **Rationale**:
  - Closes the loophole where unrelated test edits bypass quality gates.
  - Slashes LLM token usage by extracting compact test titles (~30 tokens) instead of full test bodies.

---

## ADR-010: Multi-Stage Agentic File Router for Monorepos & Semantic Test Mapping
* **Date**: 2026-09-30
* **Decision**: Replace brittle regex-based file classification with an agentic Stage 1 LLM Architectural File Router (`classifyPrFiles`) combined with defense-in-depth code gates.
* **Architecture**:
  1. **Stage 1 (LLM Router)**: A single lightweight LLM call receives the list of changed source files and all available repo test files. It categorizes files into:
     - `ignored`: Database migrations, seeds, pools, server entrypoints, configs, types.
     - `covered`: Code files mapped to existing matching unit/integration test files.
     - `needs_test`: Business logic or UI components with no test coverage, generating project-idiomatic suggested test paths (e.g. `frontend/tests/unit/Header.test.tsx`).
  2. **Stage 2 (Deterministic Code Gates)**: Gitleaks secrets detection and SSRF/IP detection run in parallel (<30ms).
  3. **Stage 3 (Behavioral & Semantic Coverage Verifiers)**:
     - For `needs_test`: flags `MISSING_TEST` immediately with monorepo-accurate suggested paths.
     - For `covered`: verifies if change is behavioral (`verifyDiffNeedsTest`), and if touched in PR, verifies semantic coverage (`verifyTestCoversDiff`).
  4. **Defense-in-Depth Sanitizers**:
     - Automatically verifies that any `test_file` placed in `covered` actually exists in the available test set; if hallucinated, recovers the file to `needs_test`.
     - Recovers source file paths if a model confuses test paths with source paths in `needs_test`.
     - Preserves deterministic candidate checks as an offline/timeout fallback.
* **Alternatives Considered**:
  1. *Expanding regex heuristics for every monorepo directory* (rejected: brittle, combinatorial explosion of path patterns across multi-package projects).
  2. *Full AST dependency graph traversal* (rejected: heavy dependencies, fails on dynamic imports/microfrontends).
* **Rationale**:
  - Eliminates false positives on DB infrastructure files (`migrate.ts`, `seed.ts`, `pool.ts`).
  - Seamlessly handles monorepos (`frontend/`, `backend/`) and cross-package integration tests.
  - Consumes <150 tokens per PR, running in ~300ms.

---

## ADR-011: Orchestrator & Blackboard Session Architecture for Dynamic Test Verification
* **Date**: 2026-09-30
* **Decision**: Refactor the sequential Missing Test Gate into an event-driven `runTestOrchestrator()` powered by a shared `ReviewSession` blackboard state.
* **Architecture**:
  1. **Blackboard State (`ReviewSession`)**:
     - `testedFiles`: Map of source files to verified test files.
     - `untestedFiles`: List of source files lacking test coverage.
     - `ignoredFiles`: List of infrastructure/config files skipped.
     - `impactResults`: Cache of behavioral vs. cosmetic evaluations.
     - `flags`: Output review comments.
  2. **Dynamic Tool / Sub-Agent Dispatch**:
     - `classifyPrFiles`: Populates the blackboard with file relationships in one call.
     - `verifyDiffNeedsTest`: Called on-demand for files requiring impact analysis.
     - `verifyTestCoversDiff`: Only dispatched when a corresponding test file was modified in the PR.
  3. **Trust Existing Repository Tests (Zero False Positives)**:
     - If a test file exists in the repository (e.g. `testUltimatePipeline.ts` covering `reviewer.ts`) and is untouched in the PR, the orchestrator trusts the existing test suite and generates no false-positive warnings.
  4. **Multi-Format Test Title Extraction**:
     - `extractTestTitlesFromDiff` recognizes standard `it()`/`test()` blocks, `console.log("... Testing ...")` statements, and `// Case ...` comments, preserving intent for non-standard test suites.
  5. **Trust 1:1 Dedicated Test File Updates (`isDedicatedTestFile`)**:
     - If a PR modifies both a source file and its 1:1 dedicated unit test file (e.g. `src/engine/testDetector.ts` and `tests/testDetector.ts`), the orchestrator directly marks coverage satisfied.
     - Reserving LLM semantic verification (`verifyTestCoversDiff`) exclusively for cross-layer / indirect test relationships (e.g. `notes.routes.test.ts` covering `notes.repository.ts`) prevents context degradation and false rejections on large diffs (>400 lines).
* **Alternatives Considered**:
  1. *Rigid linear pipeline* (rejected: forced unnecessary calls on untouched files, causing false positives on reviewer.ts).
  2. *Reading full test files from GitHub for every untouched test* (rejected: excessive API calls and latency).
  3. *Calling LLM coverage check on massive 1:1 diffs* (rejected: 3B models suffer attention loss on 16k character prompts and output generic false negatives).
* **Rationale**:
  - Eliminates false positive alerts when PRs touch plumbing or engine files already covered by omnibus tests.
  - Eliminates false rejections when developers update dedicated unit tests for large source files.
  - Keeps session state clean and modular via the blackboard pattern.

---

## ADR-012: In-Memory Diff-Hashed Review Cache for Incremental PR Commits
* **Date**: 2026-10-01
* **Decision**: Implement a zero-dependency in-memory cache keyed by `${prKeyPrefix}:${chunk.file}` storing SHA-256 diff hashes and previous review comments to skip redundant LLM analysis across PR commits.
* **Architecture**:
  1. **Bounded Native Storage (`src/engine/reviewCache.ts`)**:
     - Uses standard library `Map` bounded to 500 entries (O(1) insertion-order FIFO eviction).
     - Fingerprints raw diff chunks using `node:crypto.createHash("sha256")`.
  2. **Cache Verification in Gate 4 (`src/engine/reviewer.ts`)**:
     - Fast security gates (Gitleaks, SSRF, Test Coverage) continue to evaluate the entire PR on every commit.
     - Gate 4 checks the cache: if the file diff hash matches, the LLM call is bypassed and previous comments for that file are reused.
     - If the file diff changed or is new, the LLM is invoked and the cache is updated.
  3. **Lifecycle Eviction (`src/server/index.ts`)**:
     - When a PR receives a webhook event with `action: "closed"`, all cached entries for that PR are evicted via `clearPrCache()`.
* **Alternatives Considered**:
  1. *Redis external cache* (rejected: unnecessary operational complexity, daemon dependency, and network overhead for single-instance bot).
  2. *Commit-range diffing (`before..after`)* (rejected: loses whole-PR invariant verification and risks forgetting unaddressed issues from earlier commits).
* **Rationale**:
  - Reduces LLM token usage and latency on multi-commit PRs while guaranteeing that unchanged files retain their open issue comments.
  - Zero external dependencies.

---

## ADR-013: Deterministic Evaluation Benchmark Harness for Agent System Evals
* **Date**: 2026-10-03
* **Decision**: Implement an offline evaluation benchmark harness (`scripts/run_eval.ts`) using a curated golden test dataset (`tests/fixtures/eval_dataset.json`) to track Precision, Recall, F1-Score, False Positive Rate, and Latency across PR Sentinel releases.
* **Architecture**:
  1. **Self-Contained JSON Dataset**: Store golden cases as structured JSON fixtures (`id`, `description`, `diff`, `expectedIssues`). Each case contains its full raw diff string and expected `ReviewComment` targets. Clean diffs use `expectedIssues: []`.
  2. **Two-Tier Deterministic Scoring**:
     - *Tier 1 (Strict)*: `category` and `file` must match exactly (`SECRET_LEAK`, `MISSING_ERROR_HANDLING`, `MISSING_TEST`, `SSRF_OR_PRIVATE_IP`).
     - *Tier 2 (Loose)*: `line` allows $\pm 3$ line drift to absorb LLM variance in comment anchoring without non-deterministic fuzzy text matching.
  3. **One-to-One Consumption**: Matched expected issues are spliced immediately, ensuring duplicate LLM comments are correctly penalized as False Positives.
  4. **Global Macro Aggregation with Zero-Division Guards**: Metrics are calculated globally across all cases ($\sum \text{TP} / (\sum \text{TP} + \sum \text{FP})$) with fallback guards to prevent `0/0` (`NaN`) on clean-diff suites.
* **Alternatives Considered**:
  1. *Semantic / Embedding Similarity on Comment Text*: Rejected. The evaluation harness must be strictly more deterministic than the model it evaluates; semantic similarity introduces unpredictable scoring drift.
  2. *Unit tests with raw console assertions*: Rejected. Lacks aggregate precision/recall visibility, confusion matrix tracking, and historical regression benchmarking.
* **Rationale**:
  - Provides objective, reproducible verification of the agent pipeline against real-world bug categories and false-alarm resistance.
  - Bridges the gap between ML evaluation rigor and compound agent architecture.

---

## ADR-014: Architectural Boundary & Error Bubbling Model for Runtime Review
* **Date**: 2026-10-04
* **Decision**: Redefine `MISSING_ERROR_HANDLING` evaluation rules to distinguish **Suppliers (Pass-Throughs)** from **Consumers (Boundaries)**, and enforce strict distinctions for floating promises, state mutation ordering, and startup fail-fast behavior:
  1. **Supplier vs. Consumer Boundary**: Exported helpers, data repositories, and API clients that return or await a Promise are suppliers whose job is data access or transport. Errors should bubble to caller boundaries or global middleware; local catching is anti-pattern boilerplate (`catch (e) { throw e; }`) or error swallowing. Flag only at consumer boundaries (route/event handlers, UI actions, background jobs, untrusted input ingestion).
  2. **Floating Promises**: Any promise that is neither awaited, returned, nor given a `.catch()` is an unhandled floating promise and ALWAYS a violation, even inside a supplier.
  3. **State Mutation Ordering**: Awaiting an async operation *before* mutating state is safe (if the operation rejects, state remains untouched). Only flag when state is mutated *before* the failing operation (optimistic updates) without a rollback in `catch`.
  4. **Startup Fail-Fast vs. Runtime Paths**: Synchronous filesystem calls (`fs.readFileSync`) during startup/bootstrap initialization (e.g. config loading) are intended to fail fast; do not flag. Flag unhandled filesystem operations in runtime request paths.
* **Alternatives Considered**:
  1. *Whole-Repo Upstream Caller Tracing (Approach A)*: Trace callers across the repository using static AST or full-text search. Rejected due to high token cost/latency, repository boundary limits in PR diffs, and inversion of control in web frameworks where callers also rely on framework middleware rather than local `try/catch`.
  2. *Blanket Catch-All (Previous Behavior)*: Flag any fallible operation without local `try/catch`. Rejected due to recurring false positives on repositories, API clients, and sequential state hooks.
* **Rationale**:
  - Eliminates false positives on idiomatic layered architectures (repositories, API transport layers, React sequential state updates).
  - Maintained 100% Precision and 100% Clean Diff Pass Rate on the golden eval benchmark (`eval_dataset.json`).

---

## ADR-015: Autonomous ReAct Investigation Loop for Code Review
* **Date**: 2026-10-05
* **Decision**: Transition Gate 4 from a one-shot static LLM completion into an autonomous ReAct (Reason + Act) investigation loop equipped with deterministic tools:
  1. **Fail-Fast Gates Preserved**: Gitleaks secret scanning and SSRF/IP checks run as immediate pre-filters before invoking any LLM. If critical secrets are found, execution halts immediately.
  2. **Chunked Scoping & Caching**: PR diffs are reviewed per logic file chunk, backed by diff-hash caching to bypass untouched files on subsequent commits.
  3. **Tool Capabilities**: The agent is provided with minimal, focused tools:
     - `readFile(path, startLine?, lineCount?)`: Inspects surrounding context or imported symbols.
     - `searchRepo(query)`: Finds usages or definitions across repository files.
  4. **Strict Termination Guards**: A hard budget of `MAX_TURNS = 3` per file chunk prevents infinite tool loops and controls token costs.
* **Alternatives Considered**:
  1. *Blind LLM-as-a-Judge post-filter*: Rejected. Evaluates comments without access to the codebase, failing to resolve the root cause of false positives.
  2. *Full whole-diff prompt*: Rejected. Exceeds context budgets and dilutes model attention across multiple files.
* **Rationale**:
  - Shifts the system from a static prompt pipeline to a true agent that can verify hypotheses before posting comments.
  - Slashes false-positive review comments with minimal, controlled token overhead.

---

## ADR-016: Local Model Quantization Strategy for Low-Memory Hosts (Q3_K_M over Q4/3B)
* **Date**: 2026-10-06
* **Decision**: Adopt `qwen2.5-coder:7b-instruct-q3_K_M` as the default local Ollama model for development and CI testing on Apple Silicon (8GB-16GB RAM) environments.
* **Context & Problem**:
  - `qwen2.5-coder:3b` lacked multi-turn reasoning capacity and dumped raw NDJSON strings rather than adhering to structured tool protocols.
  - `qwen2.5-coder:7b` (default `Q4_K_M`, 4.7 GB) triggered severe macOS unified memory pressure and SSD swapping, causing the pipeline run to drag out to ~186 seconds.
* **Alternatives Considered**:
  1. *Stick to Cloud-Only (Groq)*: Fast (~5s), but free-tier 8,000 TPM limit causes 429 rate limit backoffs on rapid evaluation suites and requires internet access.
  2. *Revert to 3B Model*: Fast, but frequently fails logic reasoning gates and tool calling standards.
  3. *7B Q4_K_M*: High accuracy, but memory cliff on 8GB machines causes a 25x bandwidth drop due to disk swap thrashing.
* **Rationale**:
  - `Q3_K_M` (3.8 GB) stays within physical RAM on an 8GB Mac, reducing end-to-end integration test execution by ~46 seconds (25% speedup: 186s -> 140s).
  - Retains 100% gate pass rate and full tool-calling adherence without degrading defect detection precision.

---

## ADR-017: Migration to Python & AST-First Blackboard Architecture with Completion Gate
* **Date**: 2026-10-17
* **Decision**: Rewrite the PR review engine in Python 3.11 (FastAPI, Pydantic v2, Tree-sitter) adopting a staged Blackboard state machine and a code-enforced Completion Gate:
  1. **Strict Separation of Concerns**: "The AI chooses, code guarantees." The AI orchestrator selects the order of work and calls read-only tools, but pure code evaluates the completion gate before allowing `finish()`.
  2. **Read-Only Agents & Deterministic Formatting**: Agents return structured JSON schemas with typed decision fields and a single sanitized `<reflection>` field. Agents never produce markdown comments; the orchestrator renders comments from a fixed template.
  3. **Multi-Language Architecture**: Language-specific logic is abstracted into `languages/<lang>/` adapters (`adapter.yml`, Tree-sitter `.scm` queries, and prompt snippets). Core pipeline, blackboard, and completion gate remain language-agnostic.
  4. **Pydantic v2 Schema Enforcement**: Enforces constrained decoding and structured output validation natively, eliminating runtime schema failures from small local models.
  5. **Restart Safety**: Comments carry hidden HTML markers (`<!-- prbot:fp=... -->`) allowing the in-memory `prState` to be rebuilt on restart without requiring an external database.
* **Alternatives Considered**:
  1. *Stay in TypeScript*: Rejected. Pydantic v2 provides superior constrained decoding, data modeling, and seamless interop with modern Python AI evaluation tooling.
  2. *LangChain / LangGraph Frameworks*: Rejected. The agents are lightweight single-call JSON transformers. Custom tool dispatching and completion gates keep the execution stack transparent, fast, and debuggable.
* **Rationale**:
  - Eliminates the unpredictability and runaway loops of free-form ReAct loops while retaining the strategic reasoning benefits of an agentic orchestrator.
  - Provides a clean, interview-grade architecture demonstrating disciplined AI systems engineering.


---

## ADR-018: Phase 1 Deterministic Completion Gate & AI Orchestrator Loop
* **Date**: 2026-10-18
* **Decision**: Implement the Phase 1 AI Orchestrator loop around a code-enforced, 8-rule Completion Gate and 10 single-purpose tools:
  1. **Dual Safety Fuses**: Hard-capped step budget (`max(20, 5 * file_count)`) and maximum 3 gate rejections. If either fuse trips, the run immediately terminates and defaults to `SILENT` (printing to server terminal, never posting false `CLEAN` or error noise to GitHub).
  2. **Diff AST Sanitization**: Raw unified diffs are sanitized (`extract_code_from_diff`) before AST parsing to prevent diff headers (`@@ ... @@`) from confusing language parsers (e.g. Python treating `@@` as a decorator).
  3. **Strict Stage-Differentiated Bias**:
     - Secret verification: Unsure/timeout defaults to `is_real: True` (safety first).
     - Role classification & Judge: Unsure/timeout defaults to `drop` / `supplier` (silent bias; avoids nagging developers with false defects).
  4. **Tool Isolation & Pydantic Validation**: All blackboard mutations occur strictly via validated tool outputs; orchestrator models only see compact summaries.
* **Alternatives Considered**:
  1. *Posting error messages to GitHub PR on bot crashes*: Rejected. Clutters PR discussion threads, alarms developers with internal bot stacktraces, and creates negative developer experience.
  2. *Allowing unverified test claims*: Rejected. Tests mapped by LLM must be confirmed via Tree-sitter import queries before `CoveredFile` is granted.
* **Rationale**:
  - Delivers a robust, deterministic guarantee that every PR file is verified according to language capabilities.
  - Ensures zero false "clean" approvals and zero error spam.

---

## ADR-019: Dual-Channel GitHub Feedback & Incomplete Analysis Disclosure
* **Date**: 2026-10-18
* **Decision**: Adopt a dual-channel feedback model separating lightweight run status from conversational review comments:
  1. **Dual-Channel Reporting**:
     - **GitHub Commit Status API (`pr-sentinel/review`)**: Updated on every commit (`pending` -> `success` / `failure` / `error`). Provides proof of execution and branch protection compatibility without sending notification emails or polluting the PR discussion timeline.
     - **PR Review Comments**: Reserved exclusively for actionable code findings (secrets, missing tests, unhandled async).
  2. **Audit Disclosure Footer**:
     - When `result == FINDINGS`, if any files failed, timed out, or were truncated, the review body includes an explicit disclosure footer:
       `⚠️ Note: Automated checks were incomplete or skipped for: [files]. Please review manually.`
     - Prevents automation bias where developers falsely assume unmentioned files were verified clean.
  3. **Circuit Breaker on Consecutive Failures**:
     - If the analysis pipeline encounters 5 consecutive failures or trips safety fuses, immediately halt execution and update the commit status to `state="error"` (`"Incomplete check: analysis failed on <file>"`). Never dump raw server stacktraces or crash comments into the PR discussion.
* **Alternatives Considered**:
  1. *Always posting a comment on every push (including clean runs and failures)*: Rejected. Floods PR timelines and triggers notification fatigue across Slack and email.
  2. *Silent failure without disclosure*: Rejected. Risks developers assuming uninspected files are safe.
* **Rationale**:
  - Aligns with production GitHub App best practices: silent status checks for execution state, conversational comments only for real defects.

---

## ADR-020: Dependency Inversion for LLM Providers & Metadata-Driven Tool Registry
* **Date**: 2026-10-19
* **Decision**: Refactor Phase 1 Orchestrator to follow the Dependency Inversion Principle and establish a metadata-driven tool registry:
  1. **Strict Core Independence**: `src/pr_sentinel/phase1/orchestrator.py` has zero imports of HTTP clients (`httpx`), Ollama, or vendor SDKs. It depends strictly on abstract Protocols (`Dispatcher`, `SecretVerifier`, `FileClassifier`, `DraftJudge`).
  2. **Metadata-Driven Tool Registry**: Tools are registered in `TOOL_REGISTRY` using `ToolDefinition(name, fn, requires_llm)`. The orchestrator inspects `tool_def.requires_llm` at runtime to inject semantic LLM callers without string matching.
  3. **Isolated Provider Layer**: Vendor-specific integrations reside exclusively in `src/pr_sentinel/llm/` (e.g., `OllamaClient`). Switching providers (e.g., to Anthropic Claude or OpenAI) requires adding a single client file in `llm/` with zero modifications to the review engine.
  4. **Explicit Verification of Secrets in Test Files**: Discarded blanket exclusion of test files for secret detection. Secrets in test files are only considered benign if explicit mock/dummy indicators (`EXAMPLE`, `DUMMY`, `MOCK`, `sk_test_`) are present. High-entropy credentials in test files are flagged as blockers.
* **Alternatives Considered**:
  1. *Hardcoded vendor client inside orchestrator*: Rejected. Couples core PR review logic to a specific model provider.
  2. *Runtime key matching for tool callers*: Rejected. Fragile and error-prone as the toolset expands.
* **Rationale**:
  - Ensures production-grade extensibility, testability, and adherence to clean architectural separation of concerns.

---

## ADR-021: Advisory Reconciliation for Secret History Leaks
* **Date**: 2026-10-19
* **Decision**: Implement an advisory top-level warning when a previously detected secret is removed from the PR diff but remains in Git commit history:
  1. **Reconciliation Detection**: During Phase 2 reconciliation, if an active comment with `category == "secret"` is marked resolved (absent from the current diff), it transitions to a secret history leak.
  2. **Advisory (Non-Blocking) Posture**: To accommodate developers who have already revoked/rotated the leaked credential out-of-band, the commit status is reported as `state="success"` (`"Passed with warning: Secret in Git history (verify rotation)"`) rather than blocking merge.
  3. **Top-Level PR Review Warning**: History leaks are emitted as a top-level PR summary comment rather than inline comments (since deleted lines have no valid anchor in the current diff).
  4. **Anti-Spam State Fingerprinting**: The warning is fingerprinted in state (`history_leak:<fp>`) with `status="warned"`. Subsequent commits without new issues remain `SILENT` to prevent repetitive notification spam.
* **Alternatives Considered**:
  1. *Hard blocking commit status (`state="failure"`)*: Rejected per developer experience trade-off; prevents merging even after out-of-band credential revocation without forcing complex `git rebase` / squash history rewrites.
  2. *Inline comments on deleted lines*: Rejected; GitHub API rejects review comments targeting deleted/unanchored diff lines.
* **Rationale**:
  - Eliminates automation blind spots where deleting a secret diff falsely suggests the secret is safe.
  - Balances critical security transparency with frictionless developer ergonomics.

---

## ADR-022: Pure Advisory Reviewer Model & Zero-Block Posture
* **Date**: 2026-10-19
* **Decision**: Establish PR Sentinel as a Pure Advisory Reviewer rather than a Blocking Gatekeeper:
  1. **Zero-Block GitHub Commit Status**: The GitHub Commit Status API check (`pr-sentinel/review`) always reports `state="success"` (Green ✅), ensuring that automated false positives never lock the "Merge Pull Request" button or block emergency production hotfixes.
  2. **High-Visibility Informational Feedback**: The status description clearly surfaces the review verdict at a glance:
     - Critical/Blocker findings present: `"PR Sentinel: Review complete — X critical issue(s) posted"`
     - Warnings present: `"PR Sentinel: Review complete — X suggestion(s) posted"`
     - Clean: `"PR Sentinel: All checks passed (clean)"`
  3. **Post-Once Anti-Spam Lifecycle**: Open findings remain pinned on the PR timeline. Re-running on subsequent commits does not re-post or duplicate existing open warnings. Fixed issues are automatically resolved.
  4. **State Severity Tracking**: `PostedComment` explicitly records `severity` (`blocker`, `warning`, `info`) to maintain accurate status summaries across continuous multi-commit lifecycles.
* **Alternatives Considered**:
  1. *Enforcing Gatekeeper (`state="failure"` on blockers)*: Rejected due to false-alarm lockout risks; an AI review tool that blocks emergency deployments during outages will be disabled by development teams.
  2. *Repetitive re-posting on every commit*: Rejected; generates severe notification fatigue across Slack and email.
* **Rationale**:
  - Treats the bot as an attentive, senior pair-programming assistant while preserving final merge authority for human engineers.

---

## ADR-023: Pure Gitleaks Engine for Secret Detection & Pre-AI Redaction
* **Date**: 2026-10-19
* **Decision**: Offload Phase 0 secret detection entirely to native Gitleaks CLI (`gitleaks detect --pipe` / `gitleaks stdin`), eliminating custom Python regexes and manual Shannon entropy calculations.
* **Architecture**:
  1. **Single Secret Engine**: Gitleaks provides 160+ token signatures, token allowlisting (e.g. ignoring documentation dummy keys ending in `EXAMPLE`), and internal entropy calculations in compiled Go.
  2. **Clean Pre-Triage Pipeline**:
     - `src/pr_sentinel/phase0/secrets.py` maps unified diff lines from `@@` hunk headers to 1-based target file lines.
     - Piped diff is evaluated by Gitleaks; findings falling on added lines (`+`) are extracted as `SecretCandidate`.
     - Raw secret tokens are redacted (`[REDACTED]`) from the blackboard diff before Phase 1 LLM ingestion to prevent credential leakage to models.
  3. **Standard-Compliant Token Assertions**: Unit tests and fixtures use standard-compliant token formats (e.g. Base32 `[A-Z2-7]{16}` for AWS keys) rather than `EXAMPLE` placeholders to reflect production scanner behavior.
* **Alternatives Considered**:
  1. *Hybrid approach (Gitleaks + custom Python regex fallback)*: Rejected to avoid maintaining parallel token pattern catalogs in application code.
  2. *Custom Python regexes and entropy math only*: Rejected; cannot scale across dozens of cloud credential providers and token specifications.
* **Rationale**:
  - Maximizes reliance on battle-tested industry tools.
  - Drastically simplifies `secrets.py` and avoids code bloat.

---

## ADR-024: Two-Tier Runtime Error Detection Pipeline with Fast-Path Validation
* **Date**: 2026-10-19
* **Decision**: Adopt a Two-Tier Hybrid architecture for runtime error detection with deduplication via context injection and dual-track validation:
  1. **Tier 1 (Static Analysis - Semgrep)**: Fast, deterministic AST pattern matching runs on logic diff additions (`+`). Detects syntax and resource anti-patterns (e.g. `const-reassign`, unclosed file handles) with zero tokens.
  2. **Tier 2 (Semantic LLM Review - `run_runtime_check`)**: For contextual runtime flaws Semgrep cannot prove (unawaited `.json()`, division by zero, type mismatches, variable used before assignment).
  3. **Deduplication via Context Injection**: Known static findings are injected into `run_runtime_check` input so the LLM explicitly skips already-flagged lines and avoids duplicate comments.
  4. **Dual-Track Validation**:
     - `high_deterministic` findings (verified static patterns) **bypass `judge`** directly to the Blackboard.
     - `medium_semantic` findings (LLM proposals or heuristic static matches) are routed through `judge` for contextual verification.
  5. **Incremental Delivery**: Roll out Tier 2 (`run_runtime_check`) and validation fast-path first $\to$ benchmark $\to$ integrate Tier 1 Semgrep rules.
* **Alternatives Considered**:
  1. *Pure Static (Semgrep only)*: Rejected; cannot detect contextual logic bugs (e.g. unawaited promise chaining across helper modules).
  2. *Pure LLM (Prompting only)*: Rejected; expensive and subject to hallucinations on standard syntax/resource rules.
  3. *Blindly judging every static finding*: Rejected; wastes ~2-5s per verified deterministic finding.
* **Rationale**:
  - Combines deterministic speed with semantic depth while guarding against duplicates and false alarms.

---

## ADR-025: Self-Contained Secret Fallbacks, Severity Normalization, & Modified-File Test Trust
* **Date**: 2026-10-20
* **Decision**: Refine Phase 0 secrets, Phase 1 runtime checks, and test mapping based on benchmark ground-truth analysis:
  1. **Self-Contained Secret Fallback in Phase 0**:
     - Maintain lightweight, compiled Python regexes in `src/pr_sentinel/phase0/secrets.py` (`FALLBACK_PATTERNS`) targeting database connection strings (`postgres://...`) and loose AWS keys that default Gitleaks misses.
     - Avoids distributing or maintaining external `.gitleaks.toml` configuration files while preserving <1ms scan latency and zero token usage.
  2. **Severity Normalization**:
     - Standardize model and scanner finding severities via `normalize_severity()`:
       - `critical`, `high` $\to$ `"blocker"`
       - `medium`, `warning`, `warn` $\to$ `"warning"`
       - `low`, `info` $\to$ `"info"`
     - Ensures high-impact runtime errors and active secrets properly trigger `block` review verdicts instead of defaulting to `warn`.
  3. **Modified-File Test Trust (ADR-011 Invariant)**:
     - In `map_tests.py`, only emit a `missing_test` warning draft when a logic file is brand-new (`status == "added"`).
     - For modified files (`status == "modified"`), satisfy the Completion Gate without generating warning drafts, trusting that existing test suites already reside on the default branch.
* **Alternatives Considered**:
  1. *External .gitleaks.toml file*: Rejected to avoid path dependencies and configuration drift.
  2. *Flagging missing tests on all modified files*: Rejected; triggers high false positive rates on routine bug fixes where tests already exist in the repository.
* **Rationale**:
  - Eliminates false positive comment spam on routine bug fixes.
  - Fixes severity mapping to accurately reflect critical defects.

---

## ADR-026: Touch-Scoped Finding Resolution in Multi-Commit PRs
* **Date**: 2026-10-20
* **Decision**: In Phase 2 reconciliation (`reconcile_drafts_with_state`), restrict comment resolution to files explicitly modified or removed in the current commit (`touched_paths`):
  1. **Touch-Scoped Resolution**: An open comment on path $P$ is marked `resolved` if and only if:
     - $P \in \text{touched\_paths}$ (the file was modified or deleted in this commit), AND
     - The issue fingerprint is absent from the current commit's active drafts.
  2. **Silenced Persistence**: Open findings on files *not* modified in the current commit remain in `status = "open"`. The bot stays silent (no new comment drafts posted, preventing duplicate noise), but the finding continues to count toward open blockers.
* **Alternatives Considered**:
  1. *Global resolution against active drafts*: Rejected; causes "ghost resolutions" where pushing a commit touching unrelated files (e.g. `mod_4.py`) falsely marks open issues on untouched files (e.g. `internal/auth/config.go`) as fixed.
  2. *Dedicated 'deleted' state*: Rejected; files removed in Git are reported in `commit["files"]` with `status: "removed"`, and resolving them triggers the proper history leak lifecycle per ADR-021 without adding unnecessary state machine states.
* **Rationale**:
  - Fixes multi-commit state tracking across PR iterations.
  - Ensures blockers remain active until the author explicitly modifies or deletes the affected file.

---

## ADR-027: Diff Context & Actionable Suggestion Injection for LLM Judge
* **Date**: 2026-10-20
* **Decision**: Enhance `judge.py` and `OllamaClient.get_draft_judge()` with surrounding diff context and actionable suggestion generation:
  1. **Diff Context Extraction**: Before asking the Judge LLM to evaluate a draft, Python deterministically extracts the diff hunk around `draft.line` ($\le 200$ lines full diff, or $\pm 30$ line window) from Blackboard `PRFile.diff`.
  2. **Enclosing Block Visibility**: Solves false-alarm drops where isolated lines (e.g. `while q.size() >= 0:`) lack enclosing function context (`def drain_515(q): ... q.pop()`).
  3. **Actionable Suggestions**: The Judge provides a 1-sentence fix recommendation (`suggestion`), updating `draft.suggestion` so comments published to GitHub are immediately actionable for developers.
* **Alternatives Considered**:
  1. *Sub-agent tool loop inside Judge*: Rejected; double round-trip latency (+10s) with risk of argument hallucinations compared to 0ms deterministic Python extraction.
  2. *Tree-sitter AST extraction on diffs*: Rejected; git unified diffs are not valid syntactic source files and crash AST parsers.
* **Rationale**:
  - Eliminates hallucinated drops on critical runtime errors.
  - Improves review comment quality with concrete fix guidance.

---

## ADR-028: Adapter-Driven Export Detection & Cross-File Test Resolution
* **Date**: 2026-10-20
* **Decision**: Refine missing test coverage mapping and resolution across multi-commit PRs:
  1. **Adapter-Driven Public Export Detection**:
     - Define `publicDefinitionPatterns` in `adapter.yml` for each language (e.g. `export (function|class|const)` for JS/TS, `def` / `class` for Python).
     - In `map_tests.py`, extract newly added symbols from diff additions (`+`) and subtract any matching removed lines (`-`).
     - If a modified file adds brand-new public symbols without test coverage, emit a `missing_test` warning. Modified files that only edit existing function bodies continue to trust existing tests per ADR-025.
  2. **Cross-File Test Resolution**:
     - In Phase 2 reconciliation (`dedupe.py`), a `missing_test` warning on `logic_file` is resolved if the current commit touches a matching test file (by filename convention or diff import).
* **Alternatives Considered**:
  1. *Hardcoded language regexes in tool code*: Rejected; breaks the Open-Closed Principle and does not scale across multi-language support.
  2. *Requiring source file edits to resolve missing tests*: Rejected; developers fix missing test warnings by committing new test files, not by modifying already-written logic code.
* **Rationale**:
  - Balances noise reduction on routine bug fixes with accountability for newly introduced public API surface.
  - Correctly closes missing test warnings when authors add corresponding test suites.

---

## ADR-029: Remediation-Aware Prompt Hardening & Property-Aware Async Detection
* **Date**: 2026-10-20
* **Decision**:
  1. **Remediation-Aware Judge Prompts**:
     - Hardened user prompt in `judge.py` with explicit rules instructing the Judge that if the newly added line `(+)` already contains defensive remediation (`str()`, `await`, `try/catch`, null check), the draft is an already-resolved false alarm and must be dropped.
     - Prevents "fix hallucinations" on Commit $N+1$ where subsequent commits resolving earlier findings were falsely re-flagged.
  2. **Property-Aware Floating Promise Detection**:
     - Updated regex in `async_check.py` to `r"(?<!await\s)\b([a-zA-Z0-9_.]*(?:[Aa]sync|[Ff]etch|save|dispatch|send|publish)[a-zA-Z0-9_]*\s*\([^;]*\))(?!\s*\.catch)"`.
     - Supports property access (`api.fetchUser(id)`) and camelCase identifiers deterministically, bypassing 7B model confusion regarding `async` function declarations vs. inner `await` expressions.
* **Alternatives Considered**:
  1. *Relying solely on LLM Judge for floating promises*: Rejected; 7B models conflate `async function` declarations with inner `await` expressions and drop critical crashes.
  2. *Global diff caching across all commits*: Rejected; would suppress legitimate re-introductions of bugs.
* **Rationale**:
  - Boosted agreement on the regression suite (PR-014, PR-015, PR-016) from 57.1% (4/7) to 85.7% (6/7), achieving 100% agreement on PR-015 and PR-016.

---

## ADR-030: FastAPI Webhook Architecture with Stateless Restart Recovery
* **Date**: 2026-10-20
* **Decision**:
  1. **FastAPI Webhook Server (`app.py`)**:
     - Implement `POST /webhook` endpoint using FastAPI.
     - Enforce timing-safe HMAC SHA-256 signature verification (`hmac.compare_digest`) on unparsed request bytes (`await request.body()`).
     - Filter event types (`pull_request`) and actions (`opened`, `synchronize`, `reopened`).
     - Beat GitHub's 10-second timeout by dispatching the review pipeline to FastAPI `BackgroundTasks` and immediately returning `202 Accepted`.
  2. **Stateless Restart Recovery (`state_recovery.py`)**:
     - Encode rich metadata markers in posted review comments: `<!-- prbot:fp=...;cat=...;sev=...;status=... -->`.
     - Reconstruct `PRState.posted` dynamically from GitHub's review comments API (`pulls.list_review_comments`) with zero external database dependencies.
  3. **Direct Async Network Layer (`github.py`)**:
     - Use `httpx` to interact directly with the GitHub REST API for fetching PR files, comments, and setting advisory commit statuses (`state="success"`).
* **Alternatives Considered**:
  1. *Synchronous Webhook Execution*: Rejected; multi-turn LLM reviews take 15–35s, which exceeds GitHub's 10-second webhook timeout and triggers repeated 504 delivery failures.
  2. *Redis/Postgres for State Storage*: Rejected per Ponytail principle; GitHub comment threads are already persistent and publicly inspectable.
* **Rationale**:
  - Delivers a production-grade, database-free webhook service that survives server restarts with zero state corruption or comment spam.









## ADR-031: Native Gitleaks Integration with Zero-Code Pattern Fallback
* **Date**: 2026-10-20
* **Decision**:
  1. **Delegate All Secret Detection to Gitleaks**:
     - Remove in-Python custom regex dictionaries (`FALLBACK_PATTERNS`) from `src/pr_sentinel/phase0/secrets.py`.
     - Rely directly on `/opt/homebrew/bin/gitleaks detect --pipe` to execute Gitleaks' 160+ token rules.
  2. **Config-Driven Rule Extensions (`.gitleaks.toml`)**:
     - Manage non-standard token signatures (such as raw database connection strings `postgres://user:pass@host/db`) via standard repository configuration (`.gitleaks.toml`) rather than hardcoded Python regexes.
  3. **Diff-Index Alignment & Boundary Defense**:
     - Guard against zero-line edge cases by clamping diff line index `file_line = max(1, info[0])` before passing to GitHub review API (preventing 422 Unprocessable Entity).
     - Sanitize secret redaction order: filter empty tokens and sort raw secrets descending by length before in-place string replacement (`sorted((s for s in raw_secrets if s), key=len, reverse=True)`).
* **Alternatives Considered**:
  1. *Dual Scanner (Gitleaks + Python regex)*: Rejected per Ponytail ladder; maintaining dual rule definitions causes drift, duplicate candidate deduplication overhead, and bloated codebase.
* **Rationale**:
  - Drops ~50 lines of redundant regex boilerplate from Phase 0, achieves 100% test suite pass rate (91/91 tests in 0.93s), and unifies all rule extensions under `.gitleaks.toml`.


---

## ADR-032: Two-Stage Test Discovery Pipeline & Single Consolidated PR Report
* **Date**: 2026-10-20
* **Decision**:
  1. **Consolidated Single Conversation Comment**:
     - Replace disjointed inline diff comment threads with a single consolidated Markdown summary table posted directly to the PR conversation tab.
     - Table cleanly renders finding `Severity`, `Category`, `Location` (with deep links), `Issue`, and `Recommendation`.
  2. **Two-Stage Hybrid Test Discovery (`map_tests.py`)**:
     - **Stage 1 (Repo-wide AST Import Scan)**: Inspect all test files in the repository using full file content (via Tree-sitter import nodes). Resolves in $< 5$ ms with 0 LLM queries.
     - **Stage 2 (Agent Role Classification Fallback)**: For logic files unreferenced by direct imports, query the local LLM (`get_test_role_evaluator`) to categorize the file role: `script` (CLI runners/exempt), `integration_covered`, or `needs_unit_test`.
  3. **Strict Test File Scope & Private Function Filtering**:
     - Restrict candidate test discovery to `tests/` directories or conventional test suffixes (`test_*.py`, `*_test.py`). Disallow source directories (`src/`) from matching as test suites.
     - Exclude virtual role tags (`role:*`) and private/internal helper symbols (`_...`) from triggering `ast_test_check` false alarms.
* **Alternatives Considered**:
  1. *Flooding PR Diff with Inline Comments*: Rejected; creates review fatigue and pollutes GitHub diff navigation.
  2. *Diff-Only Test Matching*: Rejected; test suites written on default branches or imports at the top of test files outside the PR diff hunk were completely invisible.
* **Rationale**:
  - Eliminated test detection false alarms across 46 modified files in dogfooding PR #16, dropping noise from 18 spurious warnings to 5 verified findings.

---

## ADR-033: Strategic Planner and Bounded Batch Executor Architecture
* **Date**: 2026-10-21
* **Decision**:
  1. **Replace Turn-by-Turn Micro-Stepping with Two-Phase Strategic Triage**:
     - Replace the 54+ turn `while` loop with a two-phase architecture:
       - **Intake**: Extract compact `FileSignature` (paths, line counts, changed/new symbols, imports; zero raw diffs).
       - **Strategic Planner**: A single LLM prompt triage step outputting a validated `ReviewPlan` prioritizing high-risk targets for `runtime_check` (bounded to $\le 5$ files).
  2. **Strict Boundary Between Python Determinism and Semantic Budget**:
     - Python guarantees mandatory checks run unconditionally (Gitleaks secret verification, deterministic AST test discovery, async checks).
     - The LLM planner allocates expensive semantic review budget and cannot bypass baseline security invariants.
  3. **Bounded Batch Execution with Fail-Safe Fallback**:
     - Python executes tools in bounded batches over the planned target files.
     - If the LLM planner fails, times out, or returns invalid schema, fallback to `default_review_plan` with telemetry flag `planning_failed=True`.
* **Alternatives Considered**:
  1. *Per-file turn-by-turn micro-stepping (`get_dispatcher`)*: Tripped 150-step limit on large PRs (PR #16 with 46 files took 54+ turns) due to context bloat and attention drift.
  2. *Hardcoded `default_policy_dispatcher`*: Stripped autonomy from the agent, reducing it to an `if/elif` Python script.
  3. *Unbounded batching (dumping all diffs into single LLM prompt)*: Recreates context bloat and token limit exhaustion.
* **Rationale**:
  - Restores genuine agentic autonomy while dropping orchestration calls from 54+ down to 2, strictly bounds token context, and enforces non-bypassable security invariants.
  - **Empirical Validation (Combined 200-PR Live Benchmark)**:
    - Evaluated across 200 PRs (563 commits) on `qwen2.5-coder:7b`:
      - Standard 100 Dataset: 86.6% exact verdict accuracy (258/298 commits), 100% blocker recall (68/68).
      - Unseen Holdout 100 Dataset: 78.9% exact verdict accuracy (209/265 commits), 90.6% binary accuracy.
      - Combined 200-PR Total: **82.9% exact accuracy (467/563)**, **92.5% binary accuracy (521/563)**, 96.7% blocker recall (146/151).
    - Reduced review latency by ~32% (from 6.93s/commit to 4.86s/commit) with **0 timeouts, crashes, or fuse blowouts** across all 563 commits.

## ADR-034: Dead Architecture Pruning & Micro-Stepping Deprecation
* **Date**: 2026-10-22
* **Decision**:
  1. **Prune Legacy Turn-by-Turn Dispatcher Artifacts**:
     - Remove `default_policy_dispatcher` from `orchestrator.py` and its standalone test in `test_strategic_orchestrator.py`.
     - Remove `DISPATCHER_SYSTEM_PROMPT`, `normalize_tool_args`, and `get_dispatcher` from `ollama.py`.
     - Remove obsolete `Dispatcher` and `RoleClassifier` protocol declarations from `protocols.py`.
  2. **Prune Legacy Inline Comment Endpoint**:
     - Remove `post_inline_comment` from `github.py` following the adoption of single consolidated PR summary reports (ADR-032).
  3. **Purge Unused Imports & Clean Static Footprint**:
     - Strip unreferenced imports across `src/` and `tests/` flagged by `ruff` and `vulture`.
* **Alternatives Considered**:
  1. *Retain `default_policy_dispatcher` as backup*: Dead code that is never invoked in production (`run_orchestrator` directly executes `run_strategic_pipeline`) creates cognitive overhead and misleads developers into believing turn-by-turn fallback is active.
  2. *Keep `post_inline_comment` "just in case"*: ADR-032 established that multiple inline comments spam PR reviewers and trigger notification fatigue; single summary table is the permanent reporting strategy.
* **Rationale**:
  - Eliminates 186 lines of dead code and obsolete prompt templates.
  - Keeps the codebase aligned 1:1 with ADR-032 and ADR-033 architectures.
  - Guarantees clean static analysis checks (`ruff`, `vulture`) and 100% green test suite (116/116 unit tests).

---

## ADR-035: Adversarial Reviewer-Defender Pipeline with In-Memory Blackboard & Tribunal Adjudication
* **Date**: 2026-10-24
* **Decision**: Adopt a staged 5-layer Adversarial Pipeline (Prosecutor Reviewer, Defender, and Arbiter Judge) mediated by a typed, file-centric in-memory Blackboard state machine:
  1. **File-Centric In-Memory Blackboard (`Pydantic v2`)**:
     - Centralize single-run state in an in-memory Pydantic model (`BlackBoard`) serialized to `.json` for run logs and test fixtures.
     - Organize inspection state hierarchically by file (`files[path]`), tracking `status`, `diff`, in-memory full content, `review_status` (`PENDING`, `VERIFIED_CLEAN`, `HAS_FINDINGS`, `SKIPPED`), and file-scoped `findings: list[FindingRecord]`.
     - Maintain an optional top-level `global_findings: list[FindingRecord]` bucket for PR-wide advisories (e.g. Git history secret leaks).
  2. **Lean Layer 1 Deterministic Triage (< 30ms)**:
     - **Native Gitleaks Pipe Scanning**: Scans diff additions in $< 30$ms. Critical secret findings take the **Fast-Path**: written directly to the file finding list with `status: CONFIRMED` and `severity: blocker`, bypassing downstream LLM defense and judge layers.
     - **In-Place Diff Redaction**: Raw secret tokens are redacted (`[REDACTED]`) before LLM ingestion to protect credentials.
     - **File Path Skipping**: Instantly classifies lockfiles, docs, images, and minified code as `review_status = "SKIPPED"` (`skip_reason`), bypassing semantic review.
     - **Purge of Brittle Test Mapping**: Remove static missing test heuristics from Layer 1, leaving test coverage validation to dedicated CI tools (Codecov, pytest-cov) to maintain a zero-noise threshold.
  3. **Layer 2: Reviewer (Prosecutor Agent)**:
     - Scans non-skipped file diffs for semantic defects (unhandled runtime exceptions, floating promises, race conditions, broken logic invariants).
     - Emits structured candidate findings: `(file, line, category, severity, accusation)`.
     - Appends candidate findings to `files[path].findings` with `status: NEEDS_DEFENSE`.
  4. **Layer 3: Defender (Author Agent)**:
     - **1-Turn Fast Path**: Pure Python deterministically extracts the Tree-sitter AST enclosing function/method scope around the accused line and pre-injects it into the Defender prompt, resolving ~80% of defenses in 1 turn without tool calls.
     - **Targeted External Dependency Tool**: If an imported symbol outside the PR is disputed, Defender calls `read_external_symbol` (fetching via GitHub API `repos.getContent`), strictly bounded by a circuit breaker (max 2 external files per PR).
     - Yields structured verdict: `CONCEDE` (concedes bug $\to$ marked `CONFIRMED`) or `REFUTE` with concrete code evidence.
  5. **Layer 4: Judge (Arbiter Tribunal)**:
     - Impartial judge model evaluates the Reviewer's Accusation against the Defender's Rebuttal.
     - **Strict Silent Bias on Uncertainty**: If the Judge is unsure or the argument is ambiguous, it defaults to `DROP` (prioritizing high precision and eliminating false alarms).
     - If `KEEP`, Judge must provide a 1-sentence actionable fix suggestion.
     - Updates finding state to terminal `CONFIRMED` or `DROPPED`.
  6. **Deterministic Completion Gate (Pure Python)**:
     - Enforces that all files have completed inspection (`review_status != "PENDING"`) and every finding has reached a terminal status (`CONFIRMED` or `DROPPED`) before Layer 5 delivery.
  7. **Multi-Commit Diff-Hash Caching & Touch-Scoped Reconciliation**:
     - File diffs are fingerprinted with SHA-256 hashes (`hash(path + patch)`).
     - On Commit $N+1$, files with unchanged diff hashes retain their cached review status and findings with 0 LLM calls.
     - Touched or newly added files are reset to `review_status = "PENDING"` and re-evaluated with a full fresh scan.
     - Open findings on touched files are marked `RESOLVED` if absent from the fresh scan; findings on untouched files remain active without re-posting.
  8. **Layer 5: Active Delivery & Developer Notification**:
     - Aggregates all `CONFIRMED` findings across all files (including Layer 1 secrets and Layer 4 confirmed logic bugs) into a single consolidated Markdown summary report.
     - Posts a **fresh comment to the PR timeline** on each push (ensuring developers receive immediate email/Slack notifications rather than silent comment edits).
     - Sets the GitHub Commit Status check (`pr-sentinel/review`) as an advisory green/amber status badge.
* **Alternatives Considered**:
  1. *Free-form Multi-Agent Chat Room*: Rejected due to unpredictable tool loops, non-deterministic latency, and high webhook timeout risk.
  2. *Universal Defense (Sending Secrets to Defender)*: Rejected; models hallucinate rationalizations for plain-text credentials, wasting tokens and risking security lapses.
  3. *Silent In-Place Comment Editing*: Rejected; GitHub does not emit notifications for edited comments, leaving developers unaware that their fixes were checked.
  4. *Retaining Static Missing Test Heuristics*: Rejected; static file-stem matching creates chronic false alarms on omnibus integration tests.
* **Rationale**:
  - Maximizes developer trust by enforcing the Adversarial Pair + Silent Judge bias, cutting false positives to near zero.
  - Combines deterministic speed (<30ms triage) with semantic rigor while bounding token cost via diff-hash caching and 1-turn AST scope pre-injection.



