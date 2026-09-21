# System Architecture — PR Sentinel

## 1. System Overview
PR Sentinel is an automated GitHub Pull Request pre-review agent built with TypeScript and Node.js. It acts as an automated quality gate for opened/updated pull requests, analyzing git diffs via a hybrid security and AI pipeline (Gitleaks for zero-latency secret detection, plus local/cloud LLMs with schema enforcement for logic and reliability review) and posting targeted inline comments back to GitHub before senior engineers review.

---

## 2. Technology Stack & Justification
- **Runtime**: Node.js (v20+) with TypeScript (static type checking for webhook payloads and review contracts).
- **Security Engine**: Gitleaks CLI (native Go binary piped via `child_process` for 160+ industry token signatures & entropy checks in <30ms).
- **Inference Engine**: Configurable LLM interface (Local Ollama running `qwen2.5-coder:3b` with token-level JSON schema enforcement; cloud models via API in production).
- **GitHub Integration**: `@octokit/rest` & `@octokit/webhooks` (official GitHub API SDK).
- **Transport / Webhooks**: Express.js with HMAC SHA-256 signature verification.
- **Testing**: Test runner scripts executed via `tsx` against synthetic diff fixtures.

---

## 3. Core Workflows

### The Fail-Fast Hybrid Review Pipeline
```
Developer opens/updates PR on GitHub
                │
                ▼
[1] GitHub Webhook (POST /webhook)
                │
                ├── Verify HMAC SHA-256 signature
                ▼
[2] GitHub Service (Octokit)
                │
                ├── Fetch PR metadata & raw git diff
                ▼
[3] Review Pipeline (reviewDiff)
                │
                ├── Step 3A: Gitleaks Secret Gate (25ms in-memory pipe)
                │      │
                │      ├── If secrets found:
                │      │     └── [FAIL-FAST] Return immediately & block PR
                │      │         (Saves 100% of LLM compute/cost)
                │      │
                │      └── If clean:
                │            ▼
                └── Step 3B: AI Semantic Review Gate
                       ├── Ingest diff into declarative SYSTEM_PROMPT
                       ├── Enforce token-level REVIEW_SCHEMA via Ollama
                       └── Parse validated ReviewComment[]
                ▼
[4] Comment Dispatcher
                │
                ├── Post inline comments on specific file/lines
                └── Post PR summary comment
```

---

## 4. Directory Structure
```
PR_Sentinel/
├── docs/                     # Architecture, ADRs, Roadmap, Lessons
│   ├── architecture.md
│   ├── decisions.md
│   ├── important_note.md
│   └── todo.md
├── src/
│   ├── types/                # Domain contracts (ReviewComment, Webhook schemas)
│   │   └── review.ts
│   ├── engine/               # Review pipeline (Gitleaks, AI prompts, schema, runner)
│   │   ├── gitleaks.ts       # In-memory Gitleaks pipe execution
│   │   ├── prompts.ts        # Declarative LLM instructions
│   │   ├── schema.ts         # JSON Schema for grammar-constrained decoding
│   │   ├── parser.ts         # Response sanitizer
│   │   └── reviewer.ts       # Fail-Fast orchestrator
│   ├── github/               # Octokit client, webhook signature verification
│   └── server/               # Express webhook endpoint & routing
├── tests/
│   └── testReviewer.ts       # Synthetic diff eval suite (6 cases)
├── .gitignore
├── package.json
└── tsconfig.json
```
