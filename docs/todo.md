# PR Sentinel — Roadmap & Priorities

## Milestone 1: Local Core & PR Review Engine
- [ ] Understand PR lifecycle, git diffs, and GitHub webhook payload structure
- [ ] Define the Review Engine schema & prompt contract (Secrets, I/O Error Handling, Test Coverage)
- [ ] Build standalone review engine (inputs raw diff -> outputs structured comments)
- [ ] Unit test review engine against synthetic diff fixtures (leak, missing try/catch, missing tests)

## Milestone 2: Webhook Server & GitHub Integration
- [ ] Initialize TypeScript / Node.js project scaffold
- [ ] Implement Express/Fastify webhook receiver for `pull_request` events
- [ ] Secure webhook with GitHub secret signature verification (HMAC SHA-256)
- [ ] Use Octokit to fetch PR diff and post inline/summary comments back to the PR

## Milestone 3: End-to-End Test with Live GitHub Repo
- [ ] Expose local webhook server via tunnel (ngrok / smee.io)
- [ ] Create a test repo, open a PR with intentional flaws, and verify Sentinel reviews it correctly
