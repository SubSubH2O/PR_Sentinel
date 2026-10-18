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
