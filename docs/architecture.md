# System Architecture — PR Sentinel (v2)

## 1. System Overview
PR Sentinel is an automated GitHub Pull Request pre-review agent built with Python, FastAPI, and local LLMs (Ollama). It acts as an automated advisory reviewer for opened and updated pull requests:
- **Phase 0 Triage (< 50ms):** Zero-token deterministic pre-filtering via native Gitleaks pipe scanning and path/extension classification.
- **Phase 1 Strategic Review Pipeline (ADR-033):** Two-tier hybrid architecture. Zero-diff `FileSignature`s feed a Strategic Planner LLM that triages risk and allocates a bounded budget ($\le 5$ files) for deep semantic runtime checks, while deterministic tools handle secrets, test discovery, and async checks.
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
- **Testing:** `pytest` unit test suite (116 unit tests running in ~1.2s) and full 200-PR live benchmark harness (`tests/pr_sentinel_dataset_100.json` + `tests/pr_sentinel_holdout_100.json`).

---

## 2.1 Benchmark Performance (200-PR Live Suite)

The Phase 1 Strategic Planner and Bounded Batch Executor ([ADR-033](file:///Users/sjw/Documents/PR_Sentinel/docs/decisions.md)) was evaluated against a combined 200-PR benchmark suite (563 commits) running live against `qwen2.5-coder:7b`:

| Benchmark Metric | Dataset 100 (Standard) | Holdout 100 (Unseen Blind) | **Combined (200 PRs)** |
| :--- | :--- | :--- | :--- |
| **Pull Requests** | 100 PRs | 100 PRs | **200 PRs** |
| **Commits Evaluated** | 298 commits | 265 commits | **563 commits** |
| **Execution Latency** | 1,408s (~23.4 min) | 1,329s (~22.1 min) | **2,737s (~45.5 min)** |
| **Average Per-Commit Time** | 4.73s / commit | 5.01s / commit | **4.86s / commit** |
| **Exact 3-Way Verdict Accuracy** | **86.6%** (258/298) | **78.9%** (209/265) | **82.9% (467/563)** |
| **Binary Clean vs Flawed Accuracy** | **94.3%** (281/298) | **90.6%** (240/265) | **92.5% (521/563)** |
| **Blocker Detection Recall** | **100.0%** (68/68) | **93.9%** (78/83) | **96.7% (146/151)** |
| **Pipeline Crashes / Timeouts** | **0** | **0** | **0** |

### Combined 200-PR Verdict Confusion Matrix (563 Commits)
```
               Approve   Warn    Block
  Approve:     289       31      4      (Clean commits: 289 approved, 35 flagged)
  Warn:        2         86      0      (Warning commits: 86 warned, 2 approved)
  Block:       5         54      92     (Blocker commits: 146 caught, 5 missed)
```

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

    subgraph S2["Phase 1: Strategic Planner & Bounded Batch Pipeline (ADR-033)"]
        BB --> MandChecks[Python Mandatory Checks: Secrets, Tests, AST, Async]
        MandChecks --> ToolSec[run_secret_verify: LLM Filter]
        MandChecks --> ToolMap[map_tests: 2-Stage Discovery]
        
        subgraph ToolMapDetails["2-Stage Test Discovery"]
            ToolMap -->|Stage 1: < 5ms| ASTScan[AST Tree-sitter Scan in tests/]
            ASTScan -->|Import Found| Covered[Marked CoveredFile]
            ASTScan -->|No Import| AgentFallback[Stage 2: Ollama Role Classify]
            AgentFallback -->|script/integration| Exempt[Exempt / Integration Covered]
            AgentFallback -->|core_logic| Missing[Flag ⚠️ Missing Test]
        end

        MandChecks --> ToolAST[ast_test_check: Symbol Assertions]
        MandChecks --> ToolAsync[async_check: Floating Promises]
        
        MandChecks --> Planner[Strategic Planner: LLM Triage from FileSignatures]
        Planner -->|ReviewPlan <= 5 targets| BatchExec[Bounded Batch Executor]
        BatchExec --> ToolRuntime[runtime_check: Targeted Logic Files]
        BatchExec --> ToolJudge[judge: Noise Reduction]
        ToolJudge --> ToolFinish[finish: Completion Gate]
        ToolFinish --> GatePassed{Gate Invariants Met?}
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
│   ├── decisions.md          # Append-only architectural decision log (ADR-001 to ADR-034)
│   ├── important_note.md     # Key concepts and operational lessons
│   ├── todo.md               # Current priorities and roadmap
│   └── v2.md                 # Historical v2 planning specification
├── src/
│   └── pr_sentinel/
│       ├── adapters/         # Multi-language AST adapters (Python, TypeScript)
│       ├── llm/              # Ollama client, JSON prompt drivers, and Strategic Planner caller
│       ├── models/           # Pydantic models (BlackBoard, CommentDraft, PRState)
│       ├── phase0/           # Deterministic triage & Gitleaks secret scanner
│       ├── phase1/           # Strategic Runner, Planner, Completion Gate, and Tool registry
│       │   └── tools/        # async_check, runtime_check, map_tests, judge, etc.
│       ├── phase2/           # Reconcile, dedupe, renderer, and runner
│       └── server/           # FastAPI app, HMAC security, state recovery, and GitHub API
├── scripts/
│   ├── run_benchmark_100.py  # 100-PR benchmark evaluation suite
│   └── trigger_live_review.py# Real PR network evaluation runner
└── tests/
    ├── pr_sentinel_dataset_100.json # Standard benchmark dataset (100 PRs, 298 commits)
    ├── pr_sentinel_holdout_100.json # Unseen holdout benchmark dataset (100 PRs, 265 commits)
    └── unit/                 # 116 unit tests running in ~1.2s
```
