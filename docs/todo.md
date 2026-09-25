# PR Sentinel — Roadmap & Priorities

## Milestone 1: Local Core & PR Review Engine
- [x] Understand PR lifecycle, git diffs, and GitHub webhook payload structure
- [x] Define the Review Engine schema & prompt contract (Secrets, I/O Error Handling, Test Coverage)
- [x] Build standalone review engine (inputs raw diff -> outputs structured comments)
- [x] Unit test review engine against synthetic diff fixtures (leak, missing try/catch, clean diff)
- [x] Eliminate false positives on in-memory / synchronous code and standard URLs

## Milestone 2: Webhook Server & GitHub Integration (Thin Slice)
- [x] Implement Express webhook receiver for `pull_request` events
- [x] Secure webhook with GitHub secret signature verification (HMAC SHA-256 via timing-safe equal)
- [x] Use Octokit to fetch PR diff and post formatted markdown review comments back to PR
- [x] Expose local webhook server via tunnel (smee.io)
- [x] End-to-end test with live GitHub repo: verified on real PR (secrets, unhandled I/O, clean code)

## Milestone 3: Linked-File & Context Enrichment Engine
- [x] Import analysis: detect external module imports and dependencies touched in the diff
- [x] Context resolver: fetch referenced file definitions via Octokit to provide cross-file awareness
- [x] Missing test detection: verify if newly added functions/modules have corresponding test files (hybrid static + targeted LLM semantic filter)
- [x] Multi-file review prompt: combine diff + linked file snippets for contextual verification




## Milestone 4: Security & Hardening
- [x] Private IP & SSRF Verification Gate: detect hardcoded private IPs (10.x, 192.168.x, 172.16.x) and cloud metadata targets (169.254.169.254, metadata.google.internal) before LLM invocation
- [x] Universal OpenAI-Compatible LLM Client: strict fail-fast validation for local Ollama and cloud providers
- [x] Production Docker Containerization: self-contained Alpine image bundling Node 20 and Gitleaks Go binary
- [x] Developer Documentation: comprehensive README.md and .env.example for self-hosting

