# PR Sentinel — Roadmap & Priorities (v2 Python Architecture)

## Phase 0: Pre-AI Deterministic Triage (Complete)
- [x] Multi-language adapter system (`adapter.yml` + Tree-sitter parsers)
- [x] Secret scanning regex with in-place token redaction (`[REDACTED]`)
- [x] Rule-based classification (docs, lockfiles, images, generated code)
- [x] AST-based logic classification (control flow vs types/interfaces)
- [x] Unit test suite covering all Phase 0 triage logic

## Phase 1: AI Orchestrator & Deterministic Tools (Current)
- [x] Deterministic Completion Gate (`evaluate_completion_gate` enforcing 8 invariant rules)
- [x] Tool: `run_secret_verify` (LLM verification of secret candidates with bias towards safety)
- [x] Tool: `run_classifier` (LLM classification of ambiguous files into logic/non-logic/skipped)
- [x] Tool: `map_tests` (AST-verified test mapping across PR files and default branch)
- [x] Tool: `ast_test_check` (Deterministic Tree-sitter verification of touched symbols)
- [x] Tool: `async_check` (Deterministic floating promise and unhandled async detection)
- [x] Tool: `role_classify` (Consumer vs supplier role classification for async findings)
- [x] Tool: `judge` (Binary keep/drop verification for LLM-generated drafts)
- [x] Tool: `finish`
- [x] Phase 1 AI Orchestrator loop (autonomous driver with step cap & gate rejection fuse)

## Phase 2: Deterministic Post-Processor & Posting (Complete)
- [x] Deduplication against persistent `prState.posted` (prevent repeat comments via bug fingerprint)
- [x] Comment resolution (mark resolved when previous finding is fixed in subsequent commit)
- [x] Deterministic comment renderer (with hidden HTML fingerprint markers)
- [x] Final result logic (`CLEAN`, `FINDINGS`, `SILENT`) with commit status badge states
- [x] Audit disclosure footer for skipped/incomplete files (ADR-019)
- [x] Unit test suite covering all Phase 2 post-processing scenarios (5 tests)

## Phase 3: Webhook Server & E2E Validation (Next Up)
- [ ] FastAPI webhook endpoint with HMAC signature validation
- [ ] Restart safety (reconstruct `prState` from hidden comment markers)
- [ ] E2E integration test against synthetic PR fixtures
