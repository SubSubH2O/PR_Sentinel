# System Architecture — PR Sentinel

## 1. System Overview
PR Sentinel is an automated GitHub Pull Request pre-review agent built with TypeScript and Node.js. It acts as an automated quality gate for opened/updated pull requests, analyzing git diffs via a hybrid security and AI pipeline (Gitleaks for zero-latency secret detection, plus local/cloud LLMs with schema enforcement for logic and reliability review) and posting targeted inline comments back to GitHub before senior engineers review.

---

## 2. Technology Stack & Justification
- **Runtime**: Node.js (v20+) with TypeScript (static type checking for webhook payloads and review contracts).
- **Security Engine**: Gitleaks CLI (native Go binary piped via `child_process` for 160+ industry token signatures & entropy checks in <30ms).
- **Inference Engine**: Universal OpenAI-compatible LLM client (`/v1/chat/completions`) supporting Local Ollama (`qwen2.5-coder:3b`), OpenAI (`gpt-4o-mini`), Google Gemini, Groq, and DeepSeek with token-level JSON schema enforcement.
- **GitHub Integration**: `@octokit/rest` & `@octokit/webhooks` (official GitHub API SDK).
- **Transport / Webhooks**: Express.js with HMAC SHA-256 signature verification (`crypto.timingSafeEqual`).
- **Packaging & Deployment**: Standalone production Dockerfile bundling Node 20 and Gitleaks binary.
- **Testing**: Test runner scripts executed via `tsx` against synthetic diff fixtures and an omnibus multi-gate pipeline test.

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
                └── Fetch repository tree once (git.getTree)
                ▼
[3] Review Pipeline (reviewDiff)
                │
                ├── Step 3A: Gitleaks Secret Gate (25ms in-memory pipe)
                │      └── Detect credentials across all file diff chunks
                │
                ├── Step 3B: SSRF & Private IP Gate (ipDetector, <1ms in-memory)
                │      └── Detect cloud metadata (169.254.x, google.internal), private subnets, & localhost
                │
                ├── Step 3C: Missing Test Gate (testDetector)
                │      ├── Filter logic files (`isLogicFile`)
                │      ├── Check candidate test paths in PR diff and repo branch (`repos.getContent`)
                │      └── If test untouched, verify behavioral changes with targeted LLM micro-prompt
                │
                └── Step 3D: AI Semantic Review Gate (with Context Enrichment)
                       ├── Extract local relative imports & symbols (contextResolver)
                       ├── In-memory path resolution against repo tree
                       ├── Fetch up to 5 linked files & slice 50-line symbol window
                       ├── Assemble prompt: [READ-ONLY CONTEXT] + [PR DIFF]
                       ├── Enforce token-level REVIEW_SCHEMA via Universal LLM Client
                       ├── Code Gate: Deterministically drop any comments outside active diff
                       └── Parse validated ReviewComment[]
                ▼
[4] Comment Dispatcher
                │
                └── Post formatted PR review comment back to GitHub
```

---

## 4. Directory Structure
```
PR_Sentinel/
├── .dockerignore             # Docker build context exclusions
├── .env.example              # Environment variables template
├── .gitignore
├── Dockerfile                # Production Alpine container (Node 20 + Gitleaks)
├── README.md                 # Complete open-source developer & setup guide
├── package.json
├── tsconfig.json
├── docs/                     # Architecture, ADRs, Roadmap, Lessons
│   ├── architecture.md
│   ├── decisions.md
│   ├── important_note.md
│   └── todo.md
├── src/
│   ├── types/                # Domain contracts (ReviewComment, Webhook schemas)
│   │   └── review.ts
│   ├── engine/               # Review pipeline (Gitleaks, AI prompts, schema, runner)
│   │   ├── contextResolver.ts# Local import extraction, path resolution, window slicing
│   │   ├── diffCleaner.ts    # Multi-file chunker, hunk line mapper, comment stripper
│   │   ├── gitleaks.ts       # In-memory Gitleaks pipe execution
│   │   ├── ipDetector.ts     # In-memory SSRF & RFC 1918 Private IP detector
│   │   ├── llmClient.ts      # Universal OpenAI-compatible LLM client (Fail-fast)
│   │   ├── parser.ts         # Response sanitizer
│   │   ├── prompts.ts        # Declarative LLM instructions for error handling & read-only context
│   │   ├── reviewer.ts       # Pipeline orchestrator
│   │   ├── schema.ts         # JSON Schema for grammar-constrained decoding
│   │   ├── testDetector.ts   # Missing test detector & candidate path resolver
│   │   └── testPrompts.ts    # Micro-prompt & schema for test behavioral check
│   └── server/               # Express webhook endpoint & Octokit client
│       ├── github.ts         # Octokit diff fetching, tree fetch, file content, comments
│       ├── index.ts          # Express webhook server & routing
│       └── verifySignature.ts# Timing-safe HMAC SHA-256 verification
└── tests/
    ├── testContextResolver.ts# Context resolver unit suite (11 test suites)
    ├── testDetector.ts       # Test detector unit suite (16 static + 4 async cases)
    ├── testGithub.ts         # GitHub client unit suite (4 integration tests)
    ├── testIpDetector.ts     # SSRF & Private IP detector unit suite (7 test suites)
    ├── testLlmClient.ts      # LLM client fail-fast config unit suite
    ├── testReviewer.ts       # Full review engine evaluation suite (17 test cases)
    └── testUltimatePipeline.ts# Omnibus end-to-end integration test (6 gates)
```

---

## 5. Architectural Guarantees & Constraints
- **Fail-Fast Defense-in-Depth**: Gitleaks runs in-memory before invoking any LLM, catching hardcoded credentials in <30ms.
- **Strict Code Gate**: Any comments generated by AI whose `file` target does not match the active diff file are deterministically dropped before reaching GitHub, preventing phantom comments on unmodified reference files.
- **Ponytail Token Budgeting**:
  - Max 5 referenced context files per PR (circuit breaker against pathological PRs).
  - Short files (≤ 150 lines) are sent in full; larger files are sliced to 50-line windows around imported symbols.
- **Zero-Roundtrip Tree Resolution**: Fetches GitHub repository tree once per commit (`git.getTree({ recursive: "1" })`) and checks candidate extensions (`.ts`, `.tsx`, `.js`, `/index.ts`, TS ESM `.js` imports) locally in RAM.
- **Constant-Time Webhook Security**: HMAC SHA-256 signature verification uses `crypto.timingSafeEqual` on unparsed byte buffers to protect against timing attacks.



