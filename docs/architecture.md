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
                │      └── Detect credentials across all file diff chunks
                │
                ├── Step 3B: Missing Test Gate (testDetector)
                │      ├── Filter logic files (`isLogicFile`)
                │      ├── Check candidate test paths in PR diff and repo branch (`repos.getContent`)
                │      └── If test untouched, verify behavioral changes with targeted LLM micro-prompt
                │
                └── Step 3C: AI Semantic Review Gate
                       ├── Ingest cleaned diff into declarative SYSTEM_PROMPT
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
│   │   ├── diffCleaner.ts    # Multi-file chunker, hunk line mapper, comment stripper
│   │   ├── gitleaks.ts       # In-memory Gitleaks pipe execution
│   │   ├── parser.ts         # Response sanitizer
│   │   ├── prompts.ts        # Declarative LLM instructions for error handling
│   │   ├── reviewer.ts       # Pipeline orchestrator
│   │   ├── schema.ts         # JSON Schema for grammar-constrained decoding
│   │   ├── testDetector.ts   # Missing test detector & candidate path resolver
│   │   └── testPrompts.ts    # Micro-prompt & schema for test behavioral check
│   └── server/               # Express webhook endpoint & Octokit client
│       ├── github.ts         # Octokit diff fetching, repo file checks, comments
│       ├── index.ts          # Express webhook server & routing
│       └── verifySignature.ts# Timing-safe HMAC SHA-256 verification
├── tests/
│   ├── testDetector.ts       # Test detector unit suite (16 static + 4 async cases)
│   └── testReviewer.ts       # Full review engine evaluation suite (12 fixtures)
├── .gitignore
├── package.json
└── tsconfig.json
```

