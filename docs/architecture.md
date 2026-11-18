# System Architecture — PR Sentinel (v3)

## 1. System Overview
PR Sentinel is an automated GitHub Pull Request review agent built with Python, FastAPI, Tree-sitter, and local LLMs (Ollama). It acts as an advisory reviewer using a staged **Adversarial Reviewer-Defender Pipeline** with a code-enforced **Deterministic Completion Gate** and a file-centric **Blackboard state machine**:

* **Layer 1: Deterministic Triage (< 30ms):** Zero-token pre-filtering via native Gitleaks pipe scanning (fast-path secrets with in-place token redaction) and file path skipping (docs, lockfiles, images, generated code).
* **Layer 2: Reviewer (Prosecutor Agent):** Scans non-skipped diffs for semantic runtime bugs, unhandled async errors, and invariant violations. Requires `variable_name` and `dereference_line` for null findings, verified via a deterministic Tree-sitter Null-Safety Guard (`src/pr_sentinel/guards/null_safety.py`) before writing candidate findings to Blackboard as `NEEDS_DEFENSE`.
* **Layer 3: Defender (Author Agent):** Receives code with pre-injected Tree-sitter AST enclosing scope (1-turn fast-path) and targeted import lookup tools (max 2 external files), producing a `CONCEDE` or `REFUTE` verdict with evidence.
* **Layer 4: Judge (Arbiter Tribunal):** Impartial judge model evaluates disputed (`REFUTED`) findings under a **Silent Bias on uncertainty** (unsure = `DROP`), outputting terminal `CONFIRMED` (with a 1-sentence fix) or `DROPPED`.
* **Deterministic Completion Gate:** Pure Python code guarantees all files are inspected and all findings reach terminal states before delivery.
* **Layer 5: Delivery & Active Notification:** Aggregates all confirmed findings into a single consolidated PR report posted to the PR timeline (triggering notifications) alongside an advisory GitHub Commit Status badge (`state="success"`).
* **Multi-Commit Diff-Hash Caching:** SHA-256 diff fingerprinting ensures unchanged files reuse cached verdicts, while touched files are re-evaluated with fresh scans and touch-scoped resolution.

---

## 2. Technology Stack & Justification
* **Runtime & Models:** Python 3.11+ with Pydantic v2 (typed, validated Blackboard state machine in RAM, serializable to `.json` for debugging).
* **Webhook Server:** FastAPI & Uvicorn with immediate `202 Accepted` response via `BackgroundTasks` to beat GitHub's 10-second webhook timeout.
* **Security Scanner:** Native `/opt/homebrew/bin/gitleaks` CLI (`--pipe` mode) extended via `.gitleaks.toml` with RFC 3986 generic URI credential matching and Shannon entropy validation (`entropy >= 3.0`), paired with timing-safe HMAC SHA-256 (`hmac.compare_digest`).
* **AST Parser Engine:** Tree-sitter (`tree-sitter`, `tree-sitter-python`, `tree-sitter-typescript`, `tree-sitter-go`, `tree-sitter-rust`, `tree-sitter-java`) for language-agnostic AST enclosing scope extraction, symbol analysis, and deterministic null-dereference guard verification.
* **Inference Engine:** Local Ollama running `qwen2.5-coder:7b` (Q4_K_M, 4.7 GB) with structured JSON schema decoding.
* **GitHub Integration:** Asynchronous HTTP client via `httpx` (direct REST API v3 interaction for diffs, comments, and statuses with zero bloated SDKs).
* **Testing:** `pytest` unit test suite and multi-commit offline benchmark harness.

---

## 3. Core Workflows

### End-to-End Adversarial Pipeline

```mermaid
flowchart TD
    GH([GitHub PR Webhook]) -->|POST /webhook| App[FastAPI Webhook Server]
    
    subgraph S0["Intake & Security"]
        App -->|Verify HMAC SHA-256| Sec{Valid Signature?}
        Sec -->|No| R401[401 Unauthorized]
        Sec -->|Yes| BG[Enqueue BackgroundTask]
        BG -->|Return 202 Accepted| GH_Ack([GitHub Webhook 202 OK])
    end

    subgraph S1["Intake & Layer 1: Deterministic Triage (< 30ms)"]
        BG --> Fetch[Fetch PR Touched Files & Diffs]
        Fetch --> BB[(Initialize In-Memory Blackboard)]
        BB --> Gitleaks[Gitleaks Secret Scan & Diff Redaction]
        Gitleaks -->|Secret Found| FastPathSec[Fast-Path: Add CONFIRMED Secret to file]
        FastPathSec --> BB
        BB --> Triage[Path Skipper: Docs, Lockfiles, Images]
        Triage -->|Match| MarkSkip[Mark file review_status = 'SKIPPED']
        Triage -->|Code| MarkPend[Mark file review_status = 'PENDING']
        MarkSkip --> BB
        MarkPend --> BB
    end

    subgraph S2["Layer 2: Reviewer (Prosecutor)"]
        BB -->|Read PENDING Files| Reviewer[Semantic Reviewer: Diff Analysis]
        Reviewer -->|Generate Accusations| Accusation["(file, line, category, severity, accusation)"]
        Accusation --> MarkDef[Mark finding status = 'NEEDS_DEFENSE']
        MarkDef --> BB
    end

    subgraph S3["Layer 3: Defender (Author Agent)"]
        BB -->|Read NEEDS_DEFENSE| InjectScope[Python Pre-Injects AST Enclosing Scope]
        InjectScope --> Defender[Defender Agent: 1-Turn Evaluation]
        Defender -.->|Optional Import Check| ExtAPI[Targeted GitHub API Fetch: Max 2 Files]
        Defender -->|Concede| DefenseRec[Defense Record: CONCEDED]
        Defender -->|Refute| DefenseRec2[Defense Record: REFUTED]
        DefenseRec --> BB
        DefenseRec2 --> BB
    end

    subgraph S4["Layer 4: Judge (Arbiter Tribunal)"]
        BB -->|Read All Defended Findings| Judge[Impartial Judge Model]
        Judge -->|Silent Bias: Unsure/Tie/Unproven| DropFinding[Mark finding status = 'DROPPED']
        Judge -->|Keep + 1-Sentence Fix| ConfirmedJudge[Mark finding status = 'CONFIRMED']
        DropFinding --> BB
        ConfirmedJudge --> BB
    end

    subgraph S5["Completion Gate & Layer 5: Delivery"]
        BB --> Gate{Gate: All Files Done & 0 NEEDS_DEFENSE?}
        Gate -->|Yes| Render[Render Consolidated Markdown Summary]
        Render --> PostComment[Post Fresh PR Timeline Comment]
        Render --> PostStatus[Set Commit Status: state='success']
    end

    PostComment --> GH_Final([GitHub PR Updated])
    PostStatus --> GH_Final
```

---

## 4. Blackboard State Schema (Pydantic v2)

```json
{
  "pr_id": 42,
  "commit_sha": "a1b2c3d4e5",
  "files": {
    "src/auth.py": {
      "status": "modified",
      "diff_hash": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
      "review_status": "HAS_FINDINGS",
      "diff": "@@ -10,4 +10,6 @@ ...",
      "findings": [
        {
          "id": "f_98a7c2",
          "line": 42,
          "category": "runtime_error",
          "severity": "blocker",
          "source_layer": "layer2_reviewer",
          "accusation": "User could be None, raising AttributeError",
          "scope_snippet": "def get_user_profile(user_id):\n    user = find_user(user_id)\n    return user.profile",
          "defense": {
            "rebuttal": "Middleware guarantees authentication before route handler",
            "status": "REFUTED"
          },
          "judge": {
            "verdict": "DROP",
            "reason": "Route is wrapped in require_auth decorator; user cannot be None"
          },
          "actionable_fix": null,
          "final_status": "DROPPED"
        }
      ]
    },
    "package-lock.json": {
      "status": "modified",
      "diff_hash": "7f83b1657ff1fc53b92dc18148a1d65dfc2d4b1fa3d677284addd200126d9069",
      "review_status": "SKIPPED",
      "skip_reason": "lockfile",
      "findings": []
    }
  },
  "global_findings": [
    {
      "id": "gf_12345",
      "category": "secret_history_leak",
      "severity": "warning",
      "accusation": "A secret was removed from the diff but remains in Git commit history.",
      "final_status": "CONFIRMED"
    }
  ]
}
```

---

## 5. Directory Structure
```
PR_Sentinel/
├── docs/                     # Architecture, ADRs, Roadmap, Lessons
│   ├── architecture.md       # Current-state v3 architecture snapshot
│   ├── decisions.md          # Append-only architectural decision log (ADR-001 to ADR-035)
│   ├── important_note.md     # Key concepts and operational lessons
│   ├── todo.md               # Current priorities and roadmap
│   └── v2.md                 # Historical v2 planning specification
├── src/
│   └── pr_sentinel/
│       ├── adapters/         # Tree-sitter multi-language adapters (enclosing scope extractor)
│       ├── gate/             # Completion gate (invariants & verification)
│       ├── guards/           # Deterministic syntax guards (null-safety receiver verification)
│       │   └── null_safety.py
│       ├── layers/           # 5-layer pipeline:
│       │   ├── layer1_triage.py    # Deterministic triage & Gitleaks secret scanner
│       │   ├── layer2_reviewer.py  # Reviewer agent (finding extraction)
│       │   ├── layer3_defender.py  # Defender agent (with read_external_symbol tool)
│       │   ├── layer4_judge.py     # Judge agent (tribunal adjudication)
│       │   └── layer5_delivery.py  # Diff-hash cache reconciliation, renderer, commit status
│       ├── llm/              # Ollama client, structured JSON callers
│       ├── models/           # Pydantic v2 models (BlackBoard, FileRecord, FindingRecord)
│       ├── pipeline.py       # Orchestration pipeline connecting layers
│       └── server/           # FastAPI app, HMAC security, and GitHub REST API client
├── scripts/
│   ├── run_benchmark_100.py  # Benchmark evaluation runner
│   └── trigger_live_review.py# Live PR network test runner
└── tests/
    ├── pr_sentinel_dataset_100.json
    ├── pr_sentinel_holdout_100.json
    └── unit/                 # Unit test suite
```
