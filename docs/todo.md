# PR Sentinel — Roadmap & Priorities

## Milestone 1: Local Core & PR Review Engine
- [x] Understand PR lifecycle, git diffs, and GitHub webhook payload structure
- [x] Define the Review Engine schema & prompt contract (Secrets, I/O Error Handling, Test Coverage)
- [x] Build standalone review engine (inputs raw diff -> outputs structured comments)
- [x] Unit test review engine against synthetic diff fixtures (leak, missing try/catch, clean diff)
- [x] Eliminate false positives on in-memory / synchronous code and standard URLs

## Milestone 2: Linked-File & Context Enrichment Engine
- [ ] Import analysis: detect external module imports and dependencies touched in the diff
- [ ] Context resolver: fetch referenced file definitions to provide cross-file awareness
- [ ] Multi-file review prompt: combine diff + linked file snippets for contextual verification

## Milestone 3: Webhook Server & GitHub Integration
- [ ] Implement Express webhook receiver for `pull_request` events
- [ ] Secure webhook with GitHub secret signature verification (HMAC SHA-256)
- [ ] Use Octokit to fetch PR diff, pull linked files, and post inline comments back to PR

## Milestone 4: End-to-End Test with Live GitHub Repo
- [ ] Expose local webhook server via tunnel (ngrok / smee.io)
- [ ] Create test PRs with intentional defects and verify automated review comments

## Milestone 5: Advanced Security Hardening (Future)
- [ ] Private IP & SSRF Verification Tool: check hardcoded endpoints against private IP ranges (10.x, 192.168.x, 169.254.169.254 / AWS metadata) to prevent intranet leaks
