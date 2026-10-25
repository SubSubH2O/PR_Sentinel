# PR Sentinel

[![Build Status](https://img.shields.io/badge/build-passing-brightgreen.svg)](https://github.com/SubSubH2O/PR_Sentinel)
[![Version](https://img.shields.io/badge/version-3.0.0-blue.svg)](https://github.com/SubSubH2O/PR_Sentinel)
[![Python](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Model](https://img.shields.io/badge/model-Qwen2.5--Coder--7B-purple.svg)](https://ollama.com/library/qwen2.5-coder:7b)

> **Zero-noise, advisory GitHub Pull Request review agent powered by local LLMs, Tree-sitter AST guards, and an adversarial multi-party pipeline.**

PR Sentinel solves the critical flaw of traditional AI code reviewers: alert fatigue caused by speculative hallucinated bugs. By pairing deterministic triage (Gitleaks, Tree-sitter syntax guards) with a 3-phase **Prosecutor-Defender-Tribunal** pipeline, PR Sentinel rigorously verifies whether a defect causes real production crashes before posting. Operating with an advisory posture (`state="success"` status checks), it ensures pull requests are never blocked by automated tooling while delivering concrete, single-sentence actionable fixes directly to developers.

---

## Table of Contents

- [Key Features](#key-features)
- [Architecture & Workflow](#architecture--workflow)
- [Prerequisites & Dependencies](#prerequisites--dependencies)
- [Installation](#installation)
- [Configuration](#configuration)
- [Usage](#usage)
  - [1. Running the FastAPI Webhook Server](#1-running-the-fastapi-webhook-server)
  - [2. Running the Benchmark Evaluation Suite](#2-running-the-benchmark-evaluation-suite)
  - [3. Running Unit Tests](#3-running-unit-tests)
- [Project Documentation](#project-documentation)
- [License](#license)

---

## Key Features

* **Adversarial Tri-Agent Review Pipeline**:
  * **Layer 2 (Reviewer / Prosecutor)**: Scans diff additions for fatal runtime crashes, concurrency race conditions, and collection mutations.
  * **Layer 3 (Defender / Author Advocate)**: Cross-examines accusations using in-memory Tree-sitter enclosing AST scopes to prove existing defensive guards.
  * **Layer 4 (Judge / Tribunal)**: Arbitrates contested findings under a **Silent Bias on uncertainty** (if unsure $\to$ `DROP`), eliminating false alarm debates.
* **Deterministic Syntax & Null-Safety Guard**:
  * Tree-sitter AST validation inspects the receiver on cited dereference lines across Python, TypeScript/JavaScript, Java, Go, and Rust.
  * Automatically drops caller parameter speculation and unverified null claims before they reach LLM defense.
* **High-Speed Deterministic Triage (< 30ms)**:
  * Native Gitleaks CLI integration with RFC 3986 generic URI matching and Shannon entropy validation (`entropy >= 3.0`), catching hardcoded connection secrets while ignoring documentation templates (`<password>`, `${PASS}`).
  * Pure path skipping for documentation, lockfiles, images, and vendored assets.
* **Multi-Commit Diff-Hash Caching**:
  * SHA-256 fingerprinting reuses cached findings for untouched files across commits with zero LLM calls.
  * Empty-diff fast-path: instantly approves commits where buggy code was deleted.
* **Enterprise Webhook Intake**:
  * FastAPI server with timing-safe HMAC-SHA256 signature verification (`X-Hub-Signature-256`).
  * Returns `202 Accepted` in $< 50$ms and offloads reviews to `BackgroundTasks` to beat GitHub's 10-second webhook deadline.

---

## Architecture & Workflow

```mermaid
flowchart TD
    GH([GitHub PR Webhook]) -->|POST /webhook| App["FastAPI Server (202 Accepted in < 50ms)"]
    App -->|Enqueue BackgroundTask| Worker[PR Review Worker]

    subgraph L1["Layer 1: Deterministic Triage (< 30ms)"]
        Worker --> Gitleaks["Gitleaks URI & Secret Scan + Redaction"]
        Gitleaks -->|Secret Detected| FastPathSec["Fast-Path CONFIRMED Secret"]
        Gitleaks --> PathFilter["Path Filter: Skip Docs, Lockfiles, Tests"]
        FastPathSec --> BB[(In-Memory Blackboard)]
        PathFilter --> BB
    end

    subgraph L2["Layer 2: Reviewer (Prosecutor)"]
        BB -->|PENDING Files| Reviewer["Semantic Reviewer: Diff Analysis"]
        Reviewer --> ASTGuard{"Tree-sitter Null Guard: Receiver Match?"}
        ASTGuard -->|No Receiver / Param Speculation| DropGuard["Drop Accusation (Zero-Noise)"]
        ASTGuard -->|Verified Addition| Accusation["Emit (file, line, accusation)"]
        Accusation --> MarkDef["Mark NEEDS_DEFENSE"]
        MarkDef --> BB
    end

    subgraph L3["Layer 3: Defender (Author Agent)"]
        BB -->|NEEDS_DEFENSE| InjectScope["Inject Enclosing Function AST Scope"]
        InjectScope --> Defender["Defender Agent (1-Turn Evaluation)"]
        Defender -->|Concede| ConfirmedDef["Mark CONFIRMED + Actionable Fix"]
        Defender -->|Refute| Rebuttal["Rebuttal Evidence"]
        ConfirmedDef --> BB
    end

    subgraph L4["Layer 4: Judge (Arbiter Tribunal)"]
        Rebuttal --> Judge["Impartial Judge Model (Silent Bias)"]
        Judge -->|Keep| ConfirmedJudge["Mark CONFIRMED + Actionable Fix"]
        Judge -->|Drop| DroppedJudge["Mark DROPPED (Silent Bias)"]
        ConfirmedJudge --> BB
        DroppedJudge --> BB
    end

    subgraph L5["Completion Gate & Layer 5: Delivery"]
        BB --> Gate{"Completion Gate: 0 Pending & All Files Resolved?"}
        Gate -->|Pass| Render["Render Consolidated Markdown Report"]
        Render --> GitHubAPI["Post PR Timeline Comment & Advisory Status Badge"]
    end

    GitHubAPI --> Done([Author Notified & PR Green])
```

---

## Prerequisites & Dependencies

1. **Python**: `3.11+`
2. **Local LLM Runner**: [Ollama](https://ollama.com/) with `qwen2.5-coder:7b` (Q4_K_M, 4.7 GB)
   * Tested on Apple Silicon (M1/M2/M3) with 8GB RAM.
3. **Secret Scanner**: [Gitleaks](https://github.com/gitleaks/gitleaks) installed in your system `PATH`:
   ```bash
   brew install gitleaks
   ```
4. **GitHub Credentials** (for live repository webhooks):
   * GitHub Personal Access Token (or GitHub App) with `pull_requests:write` and `statuses:write` permissions.

---

## Installation

### 1. Clone Repository & Setup Virtual Environment
```bash
git clone https://github.com/SubSubH2O/PR_Sentinel.git
cd PR_Sentinel

python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

### 2. Install & Start Local LLM (Ollama)
```bash
# Pull the recommended model (Qwen 2.5 Coder 7B 4-bit)
ollama pull qwen2.5-coder:7b

# Ensure Ollama is running locally at http://localhost:11434
curl http://localhost:11434/v1/models
```

---

## Configuration

Create a `.env` file in the project root:

```ini
# Server Configuration
PORT=8000
HOST=0.0.0.0

# GitHub Integration
GITHUB_TOKEN=ghp_yourPersonalAccessTokenHere
GITHUB_WEBHOOK_SECRET=your_webhook_secret_phrase

# Local Inference Endpoint
OLLAMA_BASE_URL=http://localhost:11434/v1
OLLAMA_MODEL=qwen2.5-coder:7b
```

---

## Usage

### 1. Running the FastAPI Webhook Server

Start the production server using Uvicorn:

```bash
uvicorn src.pr_sentinel.server.app:app --host 0.0.0.0 --port 8000 --reload
```

* **Health Check**: `GET http://localhost:8000/health`
* **Webhook Endpoint**: `POST http://localhost:8000/webhook`

To expose your local port to GitHub during development, use a secure tunnel such as `ngrok` or `cloudflared`:
```bash
ngrok http 8000
```
Set your GitHub repository Webhook URL to `https://<your-tunnel-subdomain>.ngrok-free.app/webhook` with content type `application/json` and secret matching `GITHUB_WEBHOOK_SECRET`.

---

## 2. Running the Benchmark Evaluation Suite

PR Sentinel includes a multi-commit offline benchmark harness evaluated against the 100-PR holdout dataset:

```bash
# Run baseline smoke test (10 PRs, 30 commits)
python3 scripts/eval_benchmark.py --limit 10

# Run targeted evaluation on a specific PR
python3 scripts/eval_benchmark.py --pr-id HO-025

# Run full 79-PR evaluation suite (219 commits)
python3 scripts/eval_benchmark.py --limit 100 --exclude-tags coverage --log-file eval_run.log
```

---

## 3. Running Unit Tests

Execute the test suite covering triage, blackboard lifecycle, Tree-sitter scope adapters, null guards, and the FastAPI webhook server:

```bash
pytest tests/unit/ -v
```

---

## Project Documentation

Detailed technical documentation and operational knowledge are located in [`docs/`](docs/):

* [**Architecture Snapshot**](docs/architecture.md): Living system overview, layer contracts, and blackboard schemas.
* [**Decisions Log (ADRs)**](docs/decisions.md): Append-only record of all technical decisions (ADR-001 through ADR-006).
* [**Roadmap & Priorities**](docs/todo.md): Tracked milestones, completed features, and benchmark metrics.
* [**Important Notes & Key Concepts**](docs/important_note.md): Practical lessons, small model constraints, and guard design patterns.

---

## License

This project is licensed under the [MIT License](LICENSE).
