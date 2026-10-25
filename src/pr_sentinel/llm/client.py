import json
import logging
import os
import re
import time
from typing import Any
import httpx

logger = logging.getLogger("pr_sentinel.llm")


class LLMClient:
    """
    Universal OpenAI-compatible chat completions client.
    Supports local Ollama, Groq, OpenAI, Gemini, and DeepSeek via standard wire format.
    """

    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        api_key: str | None = None,
        timeout: float = 120.0,
        max_retries: int = 2,
    ):
        self.base_url = (base_url or os.getenv("LLM_BASE_URL", "http://localhost:11434/v1")).rstrip("/")
        self.model = model or os.getenv("LLM_MODEL", "qwen2.5-coder:7b-instruct-q3_K_M")
        self.api_key = api_key or os.getenv("LLM_API_KEY", "ollama")
        self.timeout = timeout
        self.max_retries = max_retries

    def chat_json(self, messages: list[dict[str, str]], schema: dict[str, Any] | None = None) -> dict[str, Any]:
        """
        Sends a chat completion request with temperature 0.0 and JSON schema enforcement.
        Parses and returns the JSON dictionary response.
        Retries up to max_retries on timeouts or connection drops.
        """
        url = f"{self.base_url}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
        }

        for attempt in range(self.max_retries + 1):
            try:
                with httpx.Client(timeout=self.timeout) as client:
                    resp = client.post(url, json=payload, headers=headers)
                    resp.raise_for_status()
                    data = resp.json()

                raw_content = data["choices"][0]["message"]["content"]
                return self._clean_and_parse_json(raw_content)
            except (httpx.TimeoutException, httpx.NetworkError) as e:
                if attempt == self.max_retries:
                    logger.error(f"LLM request failed after {self.max_retries + 1} attempts: {e}")
                    raise
                logger.warning(f"LLM request attempt {attempt + 1} failed ({e}); retrying in 2s...")
                time.sleep(2)
        return {}

    @staticmethod
    def _clean_and_parse_json(text: str) -> dict[str, Any]:
        """Strips markdown code fences and parses JSON safely."""
        cleaned = text.strip()
        # Remove ```json ... ``` or ``` ... ```
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
            cleaned = re.sub(r"\s*```$", "", cleaned)
            cleaned = cleaned.strip()

        try:
            parsed = json.loads(cleaned)
            return parsed if isinstance(parsed, dict) else {"result": parsed}
        except json.JSONDecodeError:
            # Fallback regex extraction of first JSON object
            match = re.search(r"\{.*\}", cleaned, re.DOTALL)
            if match:
                try:
                    return json.loads(match.group(0))
                except Exception:
                    pass
            return {"error": "Failed to parse JSON response", "raw": text}
