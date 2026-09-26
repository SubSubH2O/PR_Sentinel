# PR Sentinel 🛡️

Automated GitHub PR pre-review bot with a fail-fast hybrid architecture: static security gates (Gitleaks, SSRF) followed by context-enriched AI semantic review.

---

## Architecture

```mermaid
flowchart TD
    A([Developer Opens / Updates PR]) --> B["1. Webhook Ingestion &amp; Signature Verification<br/><code>POST /webhook</code> (crypto.timingSafeEqual)"]
    B -->|Valid| C["2. Fetch PR Diff &amp; Repo Tree (Octokit)"]
    B -->|Invalid| B_FAIL["401 Unauthorized"]

    C --> G1["3. Gate 1: Gitleaks Secret Scanner (&lt;30ms, 0 tokens)"]
    G1 --> G2["4. Gate 2: SSRF &amp; Private IP Detector (&lt;1ms, 0 tokens)"]
    G2 --> G3["5. Gate 3: Missing Test Detector (Static + Micro-LLM gate)"]
    G3 --> G4["6. Gate 4: AI Semantic Review (Context Enrichment + LLM)"]

    G4 --> D["7. Merge Comments &amp; Post to GitHub PR"]
```

---

## Quickstart

### 1. Clone & Install
```bash
git clone https://github.com/SubSubH2O/PR_Sentinel.git
cd PR_Sentinel
npm install
```

### 2. Configure `.env`
```bash
cp .env.example .env
```
Fill in your `WEBHOOK_SECRET`, `GITHUB_TOKEN`, and LLM details:
```env
WEBHOOK_SECRET=your_webhook_secret
GITHUB_TOKEN=ghp_your_token

# Choose Local Ollama:
LLM_BASE_URL=http://localhost:11434/v1
LLM_API_KEY=ollama
LLM_MODEL=qwen2.5-coder:3b

# Or Cloud (OpenAI, Gemini, Groq):
# LLM_BASE_URL=https://api.openai.com/v1
# LLM_API_KEY=sk-proj-...
# LLM_MODEL=gpt-4o-mini
```

### 3. Run

**Local:**
```bash
npx tsx src/server/index.ts
```

**Docker:**
```bash
docker build -t pr-sentinel .
docker run -d -p 3000:3000 --env-file .env pr-sentinel
```

Forward webhooks locally via [smee.io](https://smee.io):
```bash
npx smee-client -u https://smee.io/YOUR_CHANNEL -t http://localhost:3000/webhook
```

---

## Tests

```bash
npm test        # Omnibus end-to-end integration test (all gates)
npm run test:all # All unit test suites
```
