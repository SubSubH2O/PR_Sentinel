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




## Milestone 4: Future Improvements & Advanced Capabilities
- [ ] Private IP & SSRF Verification Tool: check hardcoded endpoints against private IP ranges (10.x, 192.168.x, 169.254.169.254 / AWS metadata) to prevent intranet leaks
- [ ] Semantic Test Legitimacy & Coverage Audit: verify tests contain meaningful assertions and exercise realistic edge/error paths rather than superficial calls or assertion-free execution

