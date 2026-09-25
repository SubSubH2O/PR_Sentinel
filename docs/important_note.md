# Important Notes & Key Concepts

## 1. Tool Argument Types from LLMs
Even if your tool schema defines parameter types as `type: "number"`, LLMs (especially smaller local models) frequently serialize arguments as strings (e.g., `{'a': '42', 'b': '17'}`).
* **Lesson**: Never assume inputs arrive in their native Python types. Always sanitize and cast (`float()`, `int()`, etc.) inside the tool body, with `try/except` guards.

## 2. Streaming vs. Non-Streaming for Agents
When an agent loop needs to inspect tool calls, set `'stream': False` in the chat payload. Otherwise, the response arrives as chunked newline-delimited JSON (NDJSON), requiring complex manual streaming parsers just to know if a tool was requested.

## 3. Argument Hallucination & Dispatch Safety
Small models often invent undeclared parameters (e.g., passing `{'a': 3, 'b': 4, 'c': 5}` to a function expecting only `a` and `b`).
* **Lesson**: Calling `tool_func(**arguments)` directly will raise `TypeError` and crash the host script. Always wrap tool execution in `try / except Exception as e` and return the error string back to the agent as `role: "tool"` so the model can correct its mistake.

## 4. Tool Pressure & System Instructions
Without a system prompt, models often feel forced to use tools even for unrelated queries (e.g. calling `multiply(0, 1)` when asked for the capital of France).
* **Lesson**: Include a system prompt clarifying that tools should only be used when strictly required.
## 5. Structured Outputs with Local LLMs: Top-Level Array Pitfall
* **Problem**: In Ollama / llama.cpp grammar-constrained decoding, root arrays (`type: "array"`) allow `[` followed immediately by `]` to terminate generation in 2 tokens. Under batch runs or after clean files, small models take this shortcut and return `[]` even when bugs are present.
* **Solution**:
  1. Wrap the schema in a root object (`type: "object"`).
  2. Put a `summary` string and `has_violations: boolean` field *before* the `comments` array. Autoregressive token generation forces the model to evaluate the code first (Schema Chain-of-Thought).
  3. Use `temperature: 0` for deterministic, reproducible code review.

## 6. Secret Scanner Test Fixture Pitfall
* **Problem**: Secret scanners like Gitleaks scan all committed files in the PR, including test suites. If a unit test declares a raw credential string (e.g. `const key = "sk_live_51Abc..."`), the scanner flags the test file itself as a security leak.
* **Solution**: Split test token strings across concatenations (e.g. `"sk_live_" + "51Abc..."`) so static token matching algorithms do not detect a continuous 40-character secret in source files while evaluating correctly at runtime.

## 7. SSRF Scope & Self-Scanning Prevention
* **Problem**: Static regex scanners looking for `169.254.169.254`, `metadata.google.internal`, or `localhost` will flag their own rule definition lists (e.g. `const HOSTS = [...]`) or error messages (e.g. `throw new Error("e.g. http://localhost")`) and markdown architecture docs.
* **Solution**:
  1. Restrict scans to executable code files (`.ts`, `.js`, `.tsx`, `.jsx`) and skip `.md`, `.json`, and configs.
  2. Exclude scanner definition files (`ipDetector.ts`, `prompts.ts`, `schemas.ts`) from self-inspection.
  3. Tighten pattern matching: require protocols or port bindings (`https?://localhost`, `localhost:\d+`) to prevent matching English prose.

## 8. The OpenAI-Compatible Wire Standard (/v1/chat/completions)
* **Problem**: Relying on proprietary provider SDKs (`@google/genai`, proprietary Ollama `/api/chat`) introduces vendor lock-in, duplicate fetch boilerplate, and transitive dependency churn.
* **Solution**: Adopt the OpenAI-compatible `/v1/chat/completions` REST specification. Local Ollama, OpenAI, Gemini, Groq, and DeepSeek all support this standard natively, enabling zero-code provider switching via `.env`.

## 9. Strict Fail-Fast Validation vs. Silent Defaults
* **Problem**: Silent defaults (e.g. defaulting to `http://localhost:11434` or `qwen2.5-coder:3b`) cause mysterious failures when deploying to Docker or switching to cloud providers (e.g. cloud API rejecting an unexpected local model name or container silently attempting to reach a non-existent localhost).
* **Solution**: Explicitly validate configuration at startup and throw actionable error messages immediately when required environment variables (`LLM_BASE_URL`, `LLM_MODEL`) are missing.

