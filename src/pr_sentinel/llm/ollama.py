import json
import logging
from typing import Any, Callable
import httpx

from src.pr_sentinel.phase1.protocols import (
    DraftJudge,
    FileClassifier,
    SecretVerifier,
)
from src.pr_sentinel.phase1.tools.classifier import ClassifierResponse
from src.pr_sentinel.phase1.tools.judge import JudgeResponse
from src.pr_sentinel.phase1.tools.role_classify import RoleClassifyResponse
from src.pr_sentinel.phase1.tools.secret_verify import SecretVerifyResponse

logger = logging.getLogger("pr_sentinel.llm.ollama")

DISPATCHER_SYSTEM_PROMPT = """You are the AI Orchestrator for PR Sentinel, an automated code review bot.
Your job is to inspect the blackboard summary and call the next tool to complete all required checks.

Available tools and their exact argument signatures:
1. "run_secret_verify": args: {"ids": ["candidate_id", ...]}
2. "run_classifier": args: {"paths": ["path/to/file", ...]}
3. "map_tests": args: {"logic_path": "path/to/logic_file"}
4. "ast_test_check": args: {"logic_path": "path/to/logic_file"}
5. "async_check": args: {"logic_path": "path/to/logic_file"}
6. "judge": args: {"draft_ids": ["draft_id", ...]}
7. "finish": args: {}

Rules:
- If there are unresolved_secrets, call run_secret_verify.
- If there are unclassified_files, call run_classifier.
- If there are unmapped_logic_files, call map_tests.
- If there are pending_ast_test_checks, call ast_test_check.
- If there are pending_async_checks, call async_check.
- If there are pending_judge_drafts, call judge.
- When all pending lists are empty, call finish.

Return ONLY a JSON object: {"tool": "<tool_name>", "args": {<exact_args>}}."""


def normalize_tool_args(tool: str, args: dict[str, Any]) -> dict[str, Any]:
    """Defensively maps common model argument aliases to the required parameters."""
    normalized = dict(args)

    if tool == "run_secret_verify":
        if "secrets" in normalized and "ids" not in normalized:
            normalized["ids"] = normalized.pop("secrets")
        elif "candidate_ids" in normalized and "ids" not in normalized:
            normalized["ids"] = normalized.pop("candidate_ids")

    elif tool == "run_classifier":
        if "files" in normalized and "paths" not in normalized:
            normalized["paths"] = normalized.pop("files")
        elif "path" in normalized and "paths" not in normalized:
            normalized["paths"] = [normalized.pop("path")]

    elif tool in ("map_tests", "ast_test_check", "async_check"):
        if "path" in normalized and "logic_path" not in normalized:
            normalized["logic_path"] = normalized.pop("path")
        elif "file" in normalized and "logic_path" not in normalized:
            normalized["logic_path"] = normalized.pop("file")

    elif tool == "judge":
        if "ids" in normalized and "draft_ids" not in normalized:
            normalized["draft_ids"] = normalized.pop("ids")

    return normalized


class OllamaClient:
    """Isolated Ollama provider implementing Dispatcher and semantic Tool callers."""

    def __init__(
        self,
        base_url: str = "http://localhost:11434/v1",
        model: str = "qwen2.5-coder:7b-instruct-q3_K_M",
        timeout: float = 30.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    def _call_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        resp = httpx.post(
            f"{self.base_url}/chat/completions",
            json={
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": 0.0,
                "response_format": {"type": "json_object"},
            },
            timeout=self.timeout,
        )
        resp.raise_for_status()
        content = resp.json()["choices"][0]["message"]["content"]
        return json.loads(content)

    def get_dispatcher(self) -> Callable[[dict], dict]:
        """Returns the orchestrator tool dispatch function."""
        def dispatcher(summary: dict) -> dict:
            user_msg = f"Current Blackboard Summary:\n{json.dumps(summary, indent=2)}\n\nWhat tool should be called next?"
            try:
                data = self._call_json(DISPATCHER_SYSTEM_PROMPT, user_msg)
                tool = data.get("tool", "")
                args = normalize_tool_args(tool, data.get("args", {}))
                return {"tool": tool, "args": args}
            except Exception as e:
                logger.exception("Ollama dispatch error: %s", e)
                return {"tool": "finish", "args": {}}

        return dispatcher

    def get_secret_verifier(self) -> SecretVerifier:
        """Returns caller for run_secret_verify."""
        def caller(prompt: str) -> SecretVerifyResponse:
            system_msg = (
                "You are an AppSec code reviewer. Analyze if the token is a REAL leaked credential or a mock dummy. "
                "Respond in JSON: {\"is_real\": true|false, \"reflection\": \"<reason>\"}. If unsure, bias towards is_real: true."
            )
            try:
                data = self._call_json(system_msg, prompt)
                return SecretVerifyResponse(
                    is_real=bool(data.get("is_real", True)),
                    reflection=str(data.get("reflection", "Ollama verification")),
                )
            except Exception as e:
                logger.warning("Ollama secret verify failed: %s", e)
                return SecretVerifyResponse(is_real=True, reflection="Fallback on Ollama error: marked real")

        return caller

    def get_file_classifier(self) -> FileClassifier:
        """Returns caller for run_classifier."""
        def caller(prompt: str) -> ClassifierResponse:
            system_msg = (
                "Classify file into category: 'logic', 'non_logic', or 'skipped'. "
                "Respond in JSON: {\"category\": \"logic\"|\"non_logic\"|\"skipped\", \"reflection\": \"<reason>\"}."
            )
            try:
                data = self._call_json(system_msg, prompt)
                cat = data.get("category", "non_logic")
                if cat not in ("logic", "non_logic", "skipped"):
                    cat = "non_logic"
                return ClassifierResponse(category=cat, reflection=str(data.get("reflection", "")))
            except Exception as e:
                logger.warning("Ollama file classify failed: %s", e)
                return ClassifierResponse(category="non_logic", reflection="Fallback on error")

        return caller

    def get_draft_judge(self) -> DraftJudge:
        """Returns caller for judge tool."""
        def caller(prompt: str) -> JudgeResponse:
            system_msg = (
                "Evaluate PR comment draft. Respond in JSON: {\"verdict\": \"keep\"|\"drop\", \"reflection\": \"<reason>\"}. "
                "If unsure, drop."
            )
            try:
                data = self._call_json(system_msg, prompt)
                verd = data.get("verdict", "drop")
                if verd not in ("keep", "drop"):
                    verd = "drop"
                return JudgeResponse(verdict=verd, reflection=str(data.get("reflection", "")))
            except Exception as e:
                logger.warning("Ollama draft judge failed: %s", e)
                return JudgeResponse(verdict="drop", reflection="Fallback on error: dropped")

        return caller

    def get_tool_callers(self) -> dict[str, Callable]:
        """Convenience method returning a mapping of all LLM-backed tool callers."""
        return {
            "run_secret_verify": self.get_secret_verifier(),
            "run_classifier": self.get_file_classifier(),
            "judge": self.get_draft_judge(),
        }
