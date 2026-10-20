# System Architecture — PR Sentinel (v2)

## 1. System Overview
PR Sentinel is an automated GitHub Pull Request pre-review agent built with Python, FastAPI, and local/cloud LLMs. It acts as an automated advisory reviewer for opened and updated pull requests:
- Performs deterministic Phase 0 triage (Gitleaks token detection + Tree-sitter AST classification) in <50ms.
- Drives an autonomous Phase 1 AI Orchestrator loop equipped with deterministic tools (`async_check`, `ast_test_check`, `map_tests`, `runtime_check`, `judge`).
- Operates under a **Pure Advisory Reviewer Model** (commit status is always green ✅ `state="success"` to avoid blocking merges, while actionable defects publish as inline comments with fix recommendations).
- Guarantees **restart safety** with zero external database dependencies by reconstructing state from hidden HTML fingerprint markers in GitHub review comments.

---

## 2. Technology Stack & Justification
- **Runtime**: Python 3.11+ with Pydantic v2 (strict type enforcement, blackboard models, and data validation).
- **Transport / Webhook Server**: FastAPI & Uvicorn with immediate `202 Accepted` response via `BackgroundTasks` to beat GitHub's 10-second timeout.
- **Security Engine**: Gitleaks binary CLI (sub-process pipe) paired with standalone high-entropy regex fallback and timing-safe HMAC SHA-256 (`hmac.compare_digest`).
- **AST Parser Engine**: Tree-sitter (`tree-sitter`, `tree-sitter-python`, `tree-sitter-typescript`) for language-agnostic syntax extraction and symbol coverage.
- **Inference Engine**: Ollama running `qwen2.5-coder:7b-instruct-q3_K_M` with instruction-tuned JSON schema decoding and temperature 0.0.
- **GitHub Integration**: Asynchronous HTTP client via `httpx` (direct REST API v3 interaction for diffs, comments, and statuses with zero bloated SDKs).
- **Testing**: `pytest` unit test suite (89 tests running in <1.0s) and full 100-PR benchmark evaluation harness (`tests/pr_sentinel_dataset_100.json`).

---

## 3. Core Workflows

### The Three-Phase Review Pipeline
```
GitHub Webhook (POST /webhook)
          │
          ├── [1] Timing-safe HMAC SHA-256 verification (security.py)
          ├── [2] Event & Action Filter (pull_request: opened, synchronize, reopened)
          ├── [3] Enqueue BackgroundTask & Return 202 Accepted (~5ms)
          │
          ▼
[Background Review Worker]
          │
          ├── [A] Fetch PR files & diffs via GitHub REST API (github.py)
          ├── [B] Fetch existing comments & reconstruct PRState (state_recovery.py)
          │
          ├── [C] Phase 0: Deterministic Triage (runner.py)
          │       ├── Gitleaks secret detection & token masking
          │       ├── Non-logic file routing (docs, lockfiles, configs)
          │       └── Tree-sitter AST classification (logic vs interface/types)
          │
          ├── [D] Phase 1: AI Orchestrator & Tool Loop (orchestrator.py)
          │       ├── Deterministic AST Tools: async_check, ast_test_check, map_tests
          │       ├── Two-tier hybrid check: runtime_check
          │       ├── Binary Draft Quality Gate: judge (keep vs drop)
          │       └── 8 Invariant Completion Gate: evaluate_completion_gate
          │
          ├── [E] Phase 2: Post-Processor & Reconciliation (runner.py, dedupe.py)
          │       ├── Reconcile drafts against PRState.posted
          │       ├── Touch-scoped bug resolution on modified files
          │       ├── Cross-file test resolution on test commits
          │       ├── Secret history leak tracking (advisory warning)
          │       └── Render comments with rich hidden HTML markers
          │
          └── [F] GitHub Publishing
                  ├── Post inline review comments (pulls/{pr}/comments)
                  └── Set commit status (success ✅ per ADR-022 Pure Advisory Model)
```

---

## 4. Directory Structure
```
PR_Sentinel/
├── docs/                     # Architecture, ADRs, Roadmap, Lessons
│   ├── architecture.md       # Current-state architecture snapshot
│   ├── decisions.md          # Append-only architectural decision log (ADR-001 to ADR-030)
│   ├── important_note.md     # Key concepts and operational lessons
│   ├── todo.md               # Current priorities and roadmap
│   └── v2.md                 # v2 Python architecture specification
├── src/
│   └── pr_sentinel/
│       ├── adapters/         # Multi-language AST adapters (Python, TypeScript)
│       ├── llm/              # Ollama client, JSON prompt drivers, and dispatchers
│       ├── models/           # Pydantic models (BlackBoard, CommentDraft, PRState)
│       ├── phase0/           # Deterministic triage & Gitleaks secret scanner
│       ├── phase1/           # Orchestrator, Completion Gate, and Tool registry
│       │   └── tools/        # async_check, runtime_check, map_tests, judge, etc.
│       ├── phase2/           # Reconcile, dedupe, renderer, and runner
│       └── server/           # FastAPI app, HMAC security, state recovery, and GitHub API
├── scripts/
│   ├── run_benchmark_100.py  # 100-PR benchmark evaluation suite
│   └── trigger_live_review.py# Real PR network evaluation runner
└── tests/
    ├── pr_sentinel_dataset_100.json # Benchmark dataset (100 PRs, 298 commits)
    └── unit/                 # 89 unit tests (test_phase2, test_security, test_webhook, etc.)
```
