# PR Sentinel

Automated GitHub Pull Request pre-review bot that combines zero-token static analysis (Gitleaks, Tree-sitter AST) with bounded local LLM review (Ollama).

## Architecture

```mermaid
flowchart TD
    subgraph Intake["PR Intake"]
        IN["PR Intake: GitHub Webhook Ingest"]
    end

    subgraph P0["Phase 0: Deterministic Triage (< 50ms)"]
        direction LR
        P0_1["Fetch PR Diffs & Comments"] --> P0_2["Reconstruct PRState from Markers"]
        P0_2 --> P0_3["Gitleaks Scan & In-Place Diff Redaction"]
        P0_3 --> P0_4["Path & Extension Classifier"]
        P0_4 --> P0_5["Extract Lightweight File Signatures"]
    end

    subgraph P1["Phase 1: Strategic Review Pipeline (Deterministic Runner)"]
        direction TB
        subgraph P1_R1["Mandatory Pre-Checks"]
            direction LR
            P1_1["Verify Real Secrets vs Mock Keys"] --> P1_2["AST Import Test Discovery"]
            P1_2 --> P1_3["LLM Test Role Fallback"]
            P1_3 --> P1_4["Symbol Assertions AST Check"]
        end
        subgraph P1_R2["Strategic Planning & Execution"]
            direction LR
            P1_5["Detect Unhandled Async Promises"] --> P1_6["Strategic Planner: Risk Triage (<= 5 targets)"]
            P1_6 --> P1_7["Bounded Batch runtime_check & Judge Filter"]
            P1_7 --> P1_8["Completion Gate: Verify Invariants"]
        end
        P1_R1 --> P1_R2
    end

    subgraph P2["Phase 2: Deduplication & Reporting"]
        direction LR
        P2_1["Diff Fingerprint Deduplication vs PRState"] --> P2_2["Consolidated Markdown Summary Table"]
        P2_2 --> P2_3["Post PR Comment & Advisory Green Status"]
    end

    BB[("BlackBoard Store<br/>(PR Memory)")]

    IN --> P0_1
    P0_5 --> P1_1
    P1_8 --> P2_1

    P0 -. State Write .-> BB
    P1 -. Read / Write .-> BB
    P2 -. State Read .-> BB
```

> 📐 **Interactive Architecture Diagram**: An editable native diagram is maintained in [`docs/architecture-flow.drawio`](docs/architecture-flow.drawio).

- **Phase 0 (Deterministic Triage)**: Scans diffs with Gitleaks for secrets (<50ms), redacts tokens in-place, and classifies files using Tree-sitter AST.
- **Phase 1 (Strategic AI Review)**: Deterministic pipeline runner executes mandatory pre-checks, uses an LLM planner to bound deep inspection to $\le 5$ high-risk files, executes tool batches, and validates invariant rules via a completion gate.
- **Phase 2 (Deduplication & Reporting)**: Matches findings against comment history using diff fingerprints and posts a single advisory summary table (`state="success"`).
- **Phase 3 (Server & State Recovery)**: FastAPI webhook receiver returns immediate `202 Accepted` and reconstructs review state directly from GitHub comment markers without a database.

## Features

- **Zero-Token Secret Gate**: Catches committed credentials in memory and redacts diffs before calling any AI models.
- **Bounded Semantic Review**: Avoids token limits and hallucination by triaging risk and inspecting only high-impact files.
- **2-Stage Test Discovery**: Tree-sitter AST test search with fallback role classification to prevent false missing-test alerts.
- **Async & Bug Detection**: Detects unhandled promises, floating async calls in route handlers, and runtime errors.
- **Single Summary Report**: Consolidates all feedback into one PR conversation table instead of spamming inline comments.
- **Pure Advisory**: Never blocks merges; keeps CI pipelines green while giving actionable feedback.

## Prerequisites

- **Python**: 3.11+
- **Gitleaks**: Installed in `PATH` (`brew install gitleaks` or package manager)
- **Ollama**: Running locally with `qwen2.5-coder:7b` (or OpenAI-compatible API)
- **GitHub Token**: Personal Access Token with `pull_requests:write`

## Installation

1. Clone the repo:
```bash
git clone https://github.com/SubSubH2O/PR_Sentinel.git
cd PR_Sentinel
```

2. Install dependencies:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

3. Configure:
```bash
cp .env.example .env
```
Set your secrets in `.env`:
```env
GITHUB_TOKEN=ghp_your_token
WEBHOOK_SECRET=your_webhook_secret
PORT=3000
LLM_BASE_URL=http://localhost:11434/v1
LLM_MODEL=qwen2.5-coder:7b-instruct-q3_K_M
```

## Usage

### 1. Start Server
```bash
uvicorn src.pr_sentinel.server.app:app --host 0.0.0.0 --port 3000
```

### 2. Forward Webhooks (Local Dev)
```bash
npx smee-client -u https://smee.io/YOUR_CHANNEL -t http://localhost:3000/webhook
```
Point GitHub repository webhook (`application/json`, event: **Pull requests**) to your smee URL.

### 3. Run Tests
```bash
pytest
```
