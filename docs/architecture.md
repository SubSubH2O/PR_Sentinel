# System Architecture — PR Sentinel (v2)

## 1. System Overview
PR Sentinel is an automated GitHub Pull Request pre-review agent built with Python, FastAPI, and local LLMs (Ollama). It acts as an automated advisory reviewer for opened and updated pull requests:
- **Phase 0 Triage (< 50ms):** Zero-token deterministic pre-filtering via native Gitleaks pipe scanning and path/extension classification.
- **Phase 1 AI Orchestrator:** Multi-tool state-machine loop over a shared `BlackBoard`, using deterministic tools (`ast_test_check`, `async_check`, `map_tests`) and calling the local LLM (`qwen2.5-coder:7b`) only for semantic tasks (`runtime_check`, `judge`, `secret_verify`, `map_tests` Stage 2).
- **Phase 2 Post-Processor & Renderer:** Diff-fingerprint deduplication against GitHub discussion state, producing a single consolidated Markdown summary table.
- **Pure Advisory Model (ADR-022):** Sets advisory commit status (`state="success"`) so PR Sentinel informs and protects developers without ever blocking merges.
- **Stateless Restart Safety (ADR-030):** Zero external databases required; dynamically recovers review state and historical comments directly from GitHub API issue markers.

---

## 2. Technology Stack & Justification
- **Runtime:** Python 3.11+ with Pydantic v2 (strict type enforcement, immutable dataclasses, blackboard models).
- **Transport / Webhook Server:** FastAPI & Uvicorn with immediate `202 Accepted` response via `BackgroundTasks` to beat GitHub's 10-second webhook timeout.
- **Security Engine:** Native `/opt/homebrew/bin/gitleaks` CLI (sub-process pipe) extended via `.gitleaks.toml`, paired with timing-safe HMAC SHA-256 (`hmac.compare_digest`).
- **AST Parser Engine:** Tree-sitter (`tree-sitter`, `tree-sitter-python`, `tree-sitter-typescript`) for language-agnostic syntax extraction and symbol coverage.
- **Inference Engine:** Local Ollama running `qwen2.5-coder:7b-instruct-q3_K_M` with JSON schema decoding and temperature 0.0.
- **GitHub Integration:** Asynchronous HTTP client via `httpx` (direct REST API v3 interaction for diffs, comments, and statuses with zero bloated SDKs).
- **Testing:** `pytest` unit test suite (96 tests running in 1.09s) and full 100-PR benchmark evaluation harness (`tests/pr_sentinel_dataset_100.json`).

---

## 3. Core Workflows

### End-to-End Pipeline Architecture

```mermaid
flowchart TD
    GH([GitHub PR Event]) -->|POST /webhook| App[FastAPI Webhook Server]
    
    subgraph S0["Intake & Security"]
        App -->|Verify HMAC SHA-256| Sec{Valid Signature?}
        Sec -->|No| R401[401 Unauthorized]
        Sec -->|Yes| BG[Enqueue BackgroundTask]
        BG -->|Return 202 Accepted| GH_Ack([GitHub Webhook 202 OK])
    end

    subgraph S1["Phase 0: Deterministic Triage (< 50ms)"]
        BG --> Fetch[Fetch PR Diffs & Comments]
        Fetch --> Recover[Reconstruct PRState from GitHub Comments]
        Recover --> Phase0[Phase 0 Runner]
        Phase0 --> Gitleaks[Gitleaks Secret Scan & In-place Redaction]
        Phase0 --> Classify[Path / Extension Classifier]
        Classify --> BB[(Initialize BlackBoard)]
    end

    subgraph S2["Phase 1: Multi-Tool Orchestrator Loop"]
        BB --> Dispatcher{Default Policy Dispatcher}
        Dispatcher -->|Secrets Pending| ToolSec[run_secret_verify: LLM Filter]
        Dispatcher -->|Logic Files Pending| ToolMap[map_tests: 2-Stage Discovery]
        
        subgraph ToolMapDetails["2-Stage Test Discovery"]
            ToolMap -->|Stage 1: < 5ms| ASTScan[AST Tree-sitter Scan in tests/]
            ASTScan -->|Import Found| Covered[Marked CoveredFile]
            ASTScan -->|No Import| AgentFallback[Stage 2: Ollama Role Classify]
            AgentFallback -->|script/integration| Exempt[Exempt / Integration Covered]
            AgentFallback -->|core_logic| Missing[Flag ⚠️ Missing Test]
        end

        Dispatcher -->|Covered Files Pending| ToolAST[ast_test_check: Symbol Assertions]
        Dispatcher -->|Async Support Pending| ToolAsync[async_check: Floating Promises]
        Dispatcher -->|Untriaged Logic| ToolRuntime[runtime_check: Fatal Bug Probe]
        Dispatcher -->|LLM Drafts Pending| ToolJudge[judge: Noise Reduction]
        Dispatcher -->|All Handled| ToolFinish[finish: Completion Gate]
        ToolFinish --> GatePassed{Gate Invariants Met?}
        GatePassed -->|No| Dispatcher
        GatePassed -->|Yes| P1Done[(Phase 1 Complete BlackBoard)]
    end

    subgraph S3["Phase 2: Deduplication & Reporting"]
        P1Done --> Dedupe[Diff-Fingerprint Reconciliation vs PRState]
        Dedupe --> Render[Render Consolidated Summary Table]
        Render --> PostReport[Post PR Summary Comment to Conversation Tab]
        Render --> PostStatus[Set Commit Status: state='success']
    end

    PostReport --> GH_Final([GitHub PR Updated])
    PostStatus --> GH_Final
```

---

## 4. Directory Structure
```
PR_Sentinel/
├── docs/                     # Architecture, ADRs, Roadmap, Lessons
│   ├── architecture.md       # Current-state architecture snapshot
│   ├── decisions.md          # Append-only architectural decision log (ADR-001 to ADR-032)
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
    └── unit/                 # 96 unit tests running in ~1.0s
```
