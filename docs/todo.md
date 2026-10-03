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




## Milestone 5: AI System Evaluation & Quality Gates
- [x] Curated golden benchmark dataset (`tests/fixtures/eval_dataset.json`) with clean diffs, secrets, SSRF, error handling, and test-gap fixtures
- [x] Deterministic offline evaluation harness (`scripts/run_eval.ts`) computing Precision, Recall, F1, Latency, and Clean Diff Pass Rate
- [x] Two-tier matching logic (strict category/file, loose line ± 3) with one-to-one consumption tracking
- [x] Upgraded cloud provider integration (Groq OpenAI-compatible endpoint) with self-healing 429 exponential backoff

## Milestone 6: Deployment & CI Automation (Next Up)
- [ ] GitHub Actions workflow to run `npm run eval` on every PR opened against PR Sentinel
- [ ] Production cloud deployment (Fly.io / Render) with Docker
- [ ] Rich PR summary review comments (collapsible details, category badges)

