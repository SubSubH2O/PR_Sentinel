# PR Sentinel — Roadmap & Priorities (v2 Python Architecture)

## Phase 0: Pre-AI Deterministic Triage (Complete)
- [x] Multi-language adapter system (`adapter.yml` + Tree-sitter parsers)
- [x] Pure Gitleaks secret detection + repository .gitleaks.toml configuration (`[REDACTED]`) (ADR-023, ADR-031)
- [x] Rule-based classification (docs, lockfiles, images, generated code)
- [x] AST-based logic classification (control flow vs types/interfaces)
- [x] Unit test suite covering all Phase 0 triage logic

## Phase 1: AI Orchestrator & Deterministic Tools (Complete)
- [x] Deterministic Completion Gate (`evaluate_completion_gate` enforcing 8 invariant rules)
- [x] Tool: `run_secret_verify` (LLM verification of secret candidates with bias towards safety)
- [x] Tool: `run_classifier` (LLM classification of ambiguous files into logic/non-logic/skipped)
- [x] Tool: `map_tests` (AST-verified test mapping across PR files and default branch)
- [x] Tool: `ast_test_check` (Deterministic Tree-sitter verification of touched symbols)
- [x] Tool: `async_check` (Deterministic floating promise and unhandled async detection)
- [x] Tool: `role_classify` (Consumer vs supplier role classification for async findings)
- [x] Tool: `runtime_check` (Two-tier hybrid runtime error review with deduplication & fast-path) (ADR-024)
- [x] Tool: `judge` (Binary keep/drop verification for LLM-generated drafts)
- [x] Tool: `finish`
- [x] Phase 1 AI Orchestrator loop (autonomous driver with step cap & gate rejection fuse)
- [x] Dependency inversion for providers & metadata-driven tool registry (ADR-020)

## Phase 2: Deterministic Post-Processor & Posting (Complete)
- [x] Deduplication against persistent `prState.posted` (prevent repeat comments via bug fingerprint)
- [x] Comment resolution (touch-scoped resolution across multi-commit PRs) (ADR-026)
- [x] Deterministic comment renderer (with hidden HTML fingerprint markers)
- [x] Final result logic (`CLEAN`, `FINDINGS`, `SILENT`) with commit status badge states
- [x] Audit disclosure footer for skipped/incomplete files (ADR-019)
- [x] Secret history leak advisory warning & anti-spam state tracking (ADR-021)
- [x] Pure Advisory Reviewer Model & Zero-Block Posture (ADR-022)
- [x] Unit test suite covering all Phase 0, 1, 2 scenarios (72 tests passing)



## Phase 3: Webhook Server & E2E Validation (Complete)
- [x] FastAPI webhook endpoint with HMAC signature validation (`app.py`, `security.py`) (ADR-030)
- [x] Immediate 202 Accepted lifecycle via BackgroundTasks to beat GitHub 10s timeout
- [x] Restart safety & zero-database state reconstruction from comment markers (`state_recovery.py`)
- [x] Direct async GitHub REST API client with httpx (`github.py`)
- [x] Live PR review runner script (`scripts/trigger_live_review.py`)
- [x] Unit test suite covering security, state recovery, and webhook routing (91 tests passing)

## Phase 4: Strategic Planner & Bounded Batch Executor (Complete)
- [x] Step 1: Define `FileSignature` and `ReviewPlan` contracts (`src/pr_sentinel/models/review_plan.py`)
- [x] Step 2: Implement compact signature extraction in Phase 0 / Intake (`src/pr_sentinel/phase0/signature.py`)
- [x] Step 3: Implement batch executor & heuristic fallback plan in Phase 1 (`src/pr_sentinel/phase1/orchestrator.py`, `src/pr_sentinel/phase1/planner.py`)
- [x] Step 4: Implement LLM strategic planner prompt & parser (`src/pr_sentinel/llm/ollama.py`)
- [x] Step 5: Benchmark against PR #16 and 200-PR live evaluation suite (ADR-033)

## Phase 5: Codebase Hardening & Dead Code Pruning (Complete)
- [x] Prune legacy turn-by-turn dispatcher, `DISPATCHER_SYSTEM_PROMPT`, and obsolete protocols (ADR-034)
- [x] Prune legacy inline comment handler (`post_inline_comment`) superseded by single summary report (ADR-032)
- [x] Clean up unused imports across `src/` and `tests/`
- [x] Sync developer README, architecture documentation, and unit tests (116 tests passing)

## Upcoming Priorities
- [ ] Expand multi-language AST coverage (Go / Rust tree-sitter adapter queries)
- [ ] CI pipeline automation: Run unit tests and evaluation suite on pull requests


