import json
import logging
from typing import Any
import httpx

logger = logging.getLogger("pr_sentinel.llm_dispatcher")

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


def create_ollama_dispatcher(
    base_url: str = "http://localhost:11434/v1",
    model: str = "qwen2.5-coder:7b-instruct-q3_K_M",
    timeout: float = 60.0,
):
    """Factory that creates an LLM tool dispatcher powered by Ollama."""

    def dispatcher(summary: dict) -> dict:
        user_message = f"Current Blackboard Summary:\n{json.dumps(summary, indent=2)}\n\nWhat tool should be called next?"

        try:
            resp = httpx.post(
                f"{base_url}/chat/completions",
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": DISPATCHER_SYSTEM_PROMPT},
                        {"role": "user", "content": user_message},
                    ],
                    "temperature": 0.0,
                    "response_format": {"type": "json_object"},
                },
                timeout=timeout,
            )
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
            parsed = json.loads(content)
            tool = parsed.get("tool", "")
            raw_args = parsed.get("args", {})
            args = normalize_tool_args(tool, raw_args)
            return {"tool": tool, "args": args}
        except Exception as e:
            logger.exception("Ollama dispatch error: %s", e)
            # Default to finish so safety gate can handle rejection
            return {"tool": "finish", "args": {}}

    return dispatcher
