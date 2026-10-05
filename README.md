# PR Sentinel 🛡️

PR Sentinel is an automated GitHub Pull Request pre-review bot built with TypeScript and Node.js. It acts as an automated quality gate for opened and updated pull requests, executing a fail-fast hybrid pipeline: zero-latency static security gates (Gitleaks, SSRF & Private IP detector) followed by context-enriched AI semantic review with strict JSON schema constraints.

---

## Key Features

- **Fail-Fast Defense-in-Depth**:
  - **Secret Detection**: In-memory Gitleaks pipe catches hardcoded credentials (API tokens, private keys) in <30ms with zero LLM token cost.
  - **SSRF & Private IP Gate**: Deterministic static scanner detects cloud metadata endpoints (`169.254.169.254`, `metadata.google.internal`), RFC 1918 private subnets (`10.x`, `172.16.x`, `192.168.x`), and development loopbacks (`localhost`) before calling any AI models.
- **Missing Test Detection**: Flags newly added logic files lacking unit test suites, with a targeted micro-LLM gate to verify real behavioral modifications vs cosmetic changes.
- **Cross-File Context Enrichment**: Parses local relative imports touched in the PR diff, fetches linked dependencies from the repository file tree in RAM, and extracts a 50-line symbol window to give the reviewer cross-file awareness.
- **Strict Code Gate**: Enforces read-only rules in prompt instructions and deterministically drops any comments targeting unmodified reference files, preventing hallucinated phantom comments.
- **Universal LLM Support**: OpenAI-compatible client allows zero-code switching between local Ollama (`qwen2.5-coder:7b-instruct-q3_K_M`), OpenAI (`gpt-4o-mini`), Google Gemini, Groq, or DeepSeek via `.env`.
- **Timing-Safe Webhook Receiver**: Built with Express and `crypto.timingSafeEqual` on raw byte buffers to eliminate HMAC SHA-256 whitespace timing attacks.

---

## Review Pipeline Architecture

```
[ Developer opens/updates PR on GitHub ]
                    │
                    ▼
[ 1. Webhook Ingestion & Security ]
  • Express receiver catches POST /webhook
  • crypto.timingSafeEqual verifies HMAC SHA-256 signature
                    │
                    ▼
[ 2. GitHub Service (Octokit) ]
  • Fetches raw git diff for the PR
  • Fetches repository tree once into memory
                    │
                    ▼
[ 3. Review Pipeline (Fail-Fast Hierarchy) ]
  │
  ├──► Gate 1A: Gitleaks Secret Gate (0 tokens, <30ms)
  │     └── Scans diff chunks for 160+ industry token signatures
  │
  ├──► Gate 1B: SSRF & Private IP Gate (0 tokens, <1ms)
  │     └── Flags cloud metadata, RFC 1918 subnets, and localhost
  │
  ├──► Gate 2: Missing Test Gate (Targeted micro-prompt)
  │     └── Verifies if modified logic files have matching tests
  │
  └──► Gate 3: Context Enrichment & Semantic Review (Full LLM)
        ├── Slices 50-line symbol context from imported files
        ├── Evaluates diff + context against strict JSON schema
        └── Code Gate: Drops comments on unmodified reference files
                    │
                    ▼
[ 4. Dispatcher ]
  • Merges comments across all gates
  • Posts structured inline review comments back to the GitHub PR
```

---

## Getting Started

### Prerequisites

- Node.js v20+
- [Gitleaks](https://github.com/gitleaks/gitleaks) installed (`brew install gitleaks` on macOS)
- [Ollama](https://ollama.ai) running locally with `qwen2.5-coder:7b-instruct-q3_K_M` (or a cloud LLM API key)

### Installation

```bash
git clone https://github.com/SubSubH2O/PR_Sentinel.git
cd PR_Sentinel
npm install
```

### Environment Configuration

Copy `.env.example` to `.env`:

```bash
cp .env.example .env
```

Edit `.env`:

```env
# GitHub Configuration
GITHUB_WEBHOOK_SECRET=your_webhook_secret
GITHUB_TOKEN=ghp_your_github_personal_access_token

# LLM Configuration (Default: Local Ollama)
LLM_BASE_URL=http://localhost:11434/v1
LLM_API_KEY=ollama
LLM_MODEL=qwen2.5-coder:7b-instruct-q3_K_M

# To switch to OpenAI:
# LLM_BASE_URL=https://api.openai.com/v1
# LLM_API_KEY=sk-...
# LLM_MODEL=gpt-4o-mini
```

---

## Running the Application

### 1. Start the Webhook Server

```bash
npx tsx src/server/index.ts
```

The server starts on port `3000` (or `PORT` specified in `.env`).

### 2. Forward Webhooks in Local Development

Use [smee.io](https://smee.io) to deliver GitHub webhook payloads to your local machine:

```bash
npx smee -u https://smee.io/YOUR_SMEE_CHANNEL -t http://localhost:3000/webhook
```

### 3. Configure GitHub Webhook

1. Go to your GitHub Repository -> **Settings** -> **Webhooks** -> **Add webhook**.
2. **Payload URL**: Your smee.io URL (or public server URL).
3. **Content type**: `application/json`.
4. **Secret**: The secret matching `GITHUB_WEBHOOK_SECRET` in `.env`.
5. **Events**: Select **Pull requests**.

---

## Running Tests

PR Sentinel includes an exhaustive test suite covering all gates and synthetic diff fixtures:

```bash
# Run the omnibus end-to-end pipeline test
npm test

# Run all test suites (SSRF, Test Detector, Context Resolver, Omnibus)
npm run test:all
```

---

## Docker Deployment

PR Sentinel includes a self-contained production `Dockerfile` bundling Node 20 and the `gitleaks` binary:

```bash
# Build the Docker image
docker build -t pr-sentinel .

# Run the container with environment variables
docker run -d \
  -p 3000:3000 \
  --env-file .env \
  --name pr-sentinel \
  pr-sentinel
```

---

## License

ISC
