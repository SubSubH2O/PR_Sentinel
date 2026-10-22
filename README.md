# PR Sentinel

Automated GitHub Pull Request pre-review bot powered by Python, Tree-sitter AST analysis, and local LLMs. It acts as an automated advisory reviewer, executing zero-token deterministic security checks before allocating a bounded AI budget for deep semantic code review.

## Architecture

PR Sentinel operates as a 4-phase review pipeline:

- **Phase 0: Deterministic Triage (< 50ms)**
  Runs zero-token static analysis on incoming pull request diffs. Executes a native Gitleaks pipe for credential scanning with in-place diff redaction, and uses Tree-sitter parsers (Python, TypeScript) to categorize files into logic vs. non-logic (filtering out docs, lockfiles, images, and type declarations).
- **Phase 1: Strategic AI Review Pipeline**
  Extracts lightweight `FileSignature`s (paths, line counts, touched symbols, imports) without full diff bloat. An LLM Strategic Planner triages risk and allocates a bounded budget ($\le 5$ high-risk files) for deep semantic runtime inspection. Mandatory deterministic checks (secret verification, AST test mapping, floating promise detection) execute unconditionally before a completion gate verifies all invariants.
- **Phase 2: Deduplication & Consolidated Reporting**
  Reconciles findings against historical PR comments via diff fingerprints to prevent duplicate alerts. Formats findings into a single Markdown summary table posted directly to the PR conversation tab under a Pure Advisory posture (`state="success"`).
- **Phase 3: Webhook Ingestion & State Recovery**
  FastAPI server verifies GitHub HMAC SHA-256 webhook signatures and returns an immediate `202 Accepted` to stay within GitHub's 10-second timeout. Stateless restart safety reconstructs review history directly from hidden comment markers (`<!-- prbot:... -->`) without external databases.

## Features

- **In-Memory Secret Detection**: Scans diffs with Gitleaks and automatically redacts exposed credentials in-place before any downstream LLM invocation.
- **Strategic Review Planner**: Eliminates context bloat and token exhaustion by evaluating lightweight signatures and bounding LLM inspection to high-risk files.
- **2-Stage Test Discovery**: Combines fast AST import scanning across the test suite with fallback semantic role classification to flag missing tests accurately.
- **Async & Runtime Defect Detection**: Detects unhandled promises, floating async calls in route consumers, and semantic runtime bugs.
- **Single Summary Report**: Consolidates all blockers, warnings, and notices into one cleanly formatted PR conversation comment instead of noisy inline threads.
- **Pure Advisory Model**: Never blocks PR merges—empowers developers with actionable feedback while keeping CI pipelines green.
- **Stateless Operation**: Recovers state directly from GitHub discussion threads, requiring no database infrastructure.

## Prerequisites

- **Python**: 3.11 or higher
- **Gitleaks**: Installed and available in `PATH` (`brew install gitleaks` on macOS, or via package manager on Linux)
- **LLM Provider**: [Ollama](https://ollama.ai) running locally with `qwen2.5-coder:7b` (or any OpenAI-compatible API endpoint)
- **GitHub Token**: Personal Access Token (or GitHub App token) with `pull_requests:write` permission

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
Edit `.env` with your credentials:
```env
GITHUB_TOKEN=ghp_your_github_token
WEBHOOK_SECRET=your_webhook_hmac_secret
PORT=3000
LLM_BASE_URL=http://localhost:11434/v1
LLM_API_KEY=ollama
LLM_MODEL=qwen2.5-coder:7b-instruct-q3_K_M
```

## Usage

### Start the Webhook Server
```bash
uvicorn src.pr_sentinel.server.app:app --host 0.0.0.0 --port 3000
```

### Forward Webhooks in Local Development
Deliver GitHub webhook payloads to your local server using a forwarding proxy (such as [smee.io](https://smee.io)):
```bash
npx smee-client -u https://smee.io/YOUR_CHANNEL -t http://localhost:3000/webhook
```

### GitHub Webhook Configuration
1. Navigate to your repository on GitHub: **Settings** -> **Webhooks** -> **Add webhook**.
2. **Payload URL**: `https://your-domain.com/webhook` (or your smee forwarding URL).
3. **Content type**: `application/json`.
4. **Secret**: Value matching `WEBHOOK_SECRET` in `.env`.
5. **Events**: Select **Pull requests**.

### Run Test Suite
```bash
# Run all unit tests
pytest

# Run the 100-PR benchmark evaluation suite
python scripts/run_benchmark_100.py
```
