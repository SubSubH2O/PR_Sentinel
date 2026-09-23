# Architecture & Technical Decision Log

## ADR-001: Choice of Primary Language — TypeScript / Node.js
* **Date**: 2026-09-19
* **Decision**: Use TypeScript on Node.js as the primary language and runtime for PR Sentinel.
* **Alternatives Considered**: Python.
* **Rationale**:
  - TypeScript provides static typing, reducing runtime bugs in complex webhook payloads and data structures.
  - First-class support for GitHub's Octokit SDK and Node-based webhook ecosystems.
  - Enables shared language and type definitions between backend services and any future dashboard frontend.
* **Trade-offs**: AI and vector database libraries are slightly more nascent/fragmented in the JS ecosystem compared to Python, but official SDKs exist for all major LLMs and vector stores.

---

## ADR-002: Choice of Secret Detection Engine — Gitleaks Pipe
* **Date**: 2026-09-20
* **Decision**: Adopt Gitleaks CLI via in-memory child process stdin piping (`gitleaks detect --pipe -f json -r -`) as a Fail-Fast pre-scan gate before LLM invocation.
* **Alternatives Considered**: 
  1. Pure LLM Secret Detection (rejected: high false-positive rate on public URLs, token cost, model guessing).
  2. Custom TypeScript Regex Scanner (rejected: high maintenance burden to keep up with 160+ industry token formats and lack of Shannon entropy detection).
* **Rationale**:
  - Gitleaks is the industry standard Go binary with 160+ battle-tested secret signatures and entropy analysis.
  - Using `--pipe` mode allows 100% in-memory scanning (under 30ms) without writing temporary files to disk.
  - Enables the **Fail-Fast Pattern**: if Gitleaks detects a critical credential leak, PR Sentinel blocks the PR immediately, saving 100% of LLM inference latency and token costs.
* **Trade-offs**: Requires the `gitleaks` binary on the host environment (installed via Homebrew locally and via `Dockerfile` in production containers).

---

## ADR-003: Webhook Receiver Architecture & HMAC SHA-256 Verification
* **Date**: 2026-09-21
* **Decision**: Implement a headless Express.js webhook receiver using raw body byte buffering for timing-safe HMAC SHA-256 signature verification (`crypto.timingSafeEqual`), Octokit for GitHub REST operations, and smee.io for local tunneling.
* **Alternatives Considered**: 
  1. Next.js / Serverless API routes (rejected: excessive overhead for a headless background worker).
  2. ngrok (rejected: requires account signup and temporary authtokens; smee.io is GitHub's official free webhook delivery proxy).
* **Rationale**:
  - Express is lightweight and provides the `express.json({ verify })` hook to retain unparsed raw byte buffers before JSON deserialization, preventing whitespace-induced hash mismatches.
  - Constant-time verification (`crypto.timingSafeEqual`) prevents timing attack vulnerabilities on the secret handshake.
  - Smee.io provides zero-configuration webhook tunneling during local development.

---

## ADR-004: Hybrid Static Pre-Filter & Semantic LLM Verification for Missing Test Detection
* **Date**: 2026-09-23
* **Decision**: Implement a two-stage hybrid detector for missing test coverage:
  1. **Stage 1 (Static Pre-Filter & Repository Check)**: Identify logic files in `src/`, generate candidate test paths (`tests/test<Name>.ts`, `tests/<name>.test.ts`, colocated `<name>.test.ts`), and verify presence in PR diff or repository branch (`repos.getContent`).
  2. **Stage 2 (Targeted LLM Semantic Verification)**: When a matching test file already exists in the repo but was untouched in the PR diff, invoke a micro-prompt on the cleaned diff hunk with `qwen2.5-coder:3b` to distinguish real behavioral changes from cosmetic renames/comments.
* **Alternatives Considered**:
  1. *Pure LLM Prompting on full diff* (rejected: token waste, hallucinated false alarms on repository structure and file layout).
  2. *AST-only Function Tracking* (rejected: requires fetching two full source files from GitHub base and head branches, fails to parse isolated diff hunks, and adds heavy AST traversal complexity).
  3. *Strict Rule: Every logic modification must touch tests* (rejected: causes frequent false alarms on comment edits, formatting, and variable renames).
* **Rationale**:
  - Leverages fast deterministic heuristics (<1ms) for file layout matching and dependency-injected file checking.
  - Automatically bypasses LLM inference for pure comment/whitespace changes via `cleanDiffForModel`.
  - Targeted LLM invocation uses ~40 tokens and ~150ms only when an untouched test needs behavioral disambiguation, delivering zero false positives on variable renames.
* **Trade-offs**: Requires projects to follow standard test naming conventions; non-standard test naming requires fallback to import search.

