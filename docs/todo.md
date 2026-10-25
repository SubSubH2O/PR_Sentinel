# PR Sentinel — v3 Implementation Roadmap

## Milestone 1: Pydantic v3 Blackboard State Models (Complete)
- [x] Define `FindingRecord` with status lifecycle (`NEEDS_DEFENSE`, `CONFIRMED`, `DROPPED`) and evaluation fields (`accusation`, `defense`, `judge`, `actionable_fix`).
- [x] Define `FileRecord` tracking `diff_hash`, `review_status` (`PENDING`, `VERIFIED_CLEAN`, `HAS_FINDINGS`, `SKIPPED`), `skip_reason`, and nested `findings`.
- [x] Define top-level `BlackBoard` model with `files: dict[str, FileRecord]` and `global_findings: list[FindingRecord]`.
- [x] Add unit tests verifying serialization, JSON dumping, and state transitions (`test_blackboard_v3.py`).

## Milestone 2: Layer 1 Deterministic Triage & File Skipping (Complete)
- [x] Refactor Phase 0 triage: retain native Gitleaks scanning with pre-LLM diff redaction.
- [x] Implement fast-path secret findings: write directly to `file.findings` with `status: CONFIRMED` and `severity: blocker`.
- [x] Implement pure path skipping for docs (`.md`), lockfiles, images, and minified assets (`review_status = "SKIPPED"`).
- [x] Prune legacy static missing test detection code and obsolete classifier heuristics.
- [x] Unit tests for Layer 1 triage (`test_layer1_triage.py`).

## Milestone 3: Tree-sitter AST Scope Extractor & Layer 3 Defender Tooling (Complete)
- [x] Implement Tree-sitter scope extractor: `get_enclosing_scope(file_content, line)` returning exact function/class boundaries and decorators in $< 1$ms.
- [x] Implement targeted external import fetcher (`read_external_symbol`) via GitHub API with strict circuit breaker (max 2 files).
- [x] Unit tests for Python, TypeScript, Go, and Rust enclosing scope extraction (`test_scope_extractor.py`).

## Milestone 4: Layer 2 (Reviewer), Layer 3 (Defender), & Layer 4 (Judge) Agents (Complete)
- [x] Design Reviewer (Prosecutor) prompt: focus on semantic runtime errors, async bugs, and invariants; outputs structured `NEEDS_DEFENSE` candidate findings.
- [x] Design Defender (Author) prompt: receives pre-injected AST scope; outputs `CONCEDE` or `REFUTE` with concrete evidence.
- [x] Design Judge (Arbiter) prompt: enforces Silent Bias on uncertainty (unsure = `DROP`); outputs `KEEP` (with 1-sentence actionable fix) or `DROP`.
- [x] Unit tests for multi-party adjudication with mocked LLM responses (`test_agent_pipeline_v3.py`).

## Milestone 5: Deterministic Completion Gate & Multi-Commit Diff Caching (Complete)
- [x] Implement v3 Completion Gate: assert all files $\ne$ `PENDING` and zero findings remain in `NEEDS_DEFENSE`.
- [x] Implement SHA-256 diff-hash cache: on Commit $N+1$, reuse cached records for untouched files; reset touched files to `PENDING` for fresh scans.
- [x] Implement touch-scoped resolution of fixed findings.
- [x] Unit tests for multi-commit PR workflows (`test_completion_gate_and_reconcile_v3.py`).

## Milestone 6: Layer 5 Delivery & Benchmark Evaluation (Complete)
- [x] Reorganize codebase into clean `layers/` and `gate/` packages matching the 5-layer architecture.
- [x] Render consolidated Markdown summary report combining Layer 1 secrets and Layer 4 confirmed logic bugs (`src/pr_sentinel/layers/layer5_delivery.py`).
- [x] Binary status delivery: single-line clean report or bullet-pointed warning with 1-line actionable fixes.
- [x] Unit tests for renderer and commit status (`test_renderer_v3.py`).
- [x] Run benchmark evaluation smoke test on 5 holdout PRs (`scripts/eval_benchmark.py --limit 5` -> 100% accuracy, 9.3s avg latency).
- [x] Run 10-PR benchmark suite (30 commits) -> 100.0% accuracy (30/30), 0 false alarms, 0 missed defects, 9.02s avg latency.
- [x] Run full 79-PR holdout benchmark evaluation (219 commits) -> 96.8% accuracy (212/219), 116/116 clean commits approved (0 false alarms), 93.2% recall (96/103 caught), 4.80s avg latency. All 7 missed commits correspond to documented ADR-006 Disputed Labels (handlers[name] and res.items.map).

## Milestone 7: FastAPI Webhook Server & GitHub Integration (Complete)
- [x] Implement `src/pr_sentinel/server/app.py`: FastAPI server with async lifecycle and 202 Accepted BackgroundTasks.
- [x] Implement HMAC-SHA256 signature validator (`X-Hub-Signature-256`) with timing-safe comparison in `src/pr_sentinel/server/security.py`.
- [x] Implement async GitHub REST client (`fetch_pull_request_files`, `fetch_file_content`, `post_comment`, `set_commit_status`) in `src/pr_sentinel/server/github.py`.
- [x] Wire webhook event payload `pull_request` -> `reconcile_commit_update` -> `run_pipeline` -> `render_pr_summary` -> post comment and commit status check.
- [x] Add unit and integration tests for webhook delivery (`tests/unit/test_webhook_server.py` - 6/6 tests passing).
