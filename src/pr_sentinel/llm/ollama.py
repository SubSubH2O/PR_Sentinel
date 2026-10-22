import json
import logging
from typing import Any, Callable
import httpx

from src.pr_sentinel.models.review_plan import FileSignature, ReviewPlan
from src.pr_sentinel.phase1.protocols import (
    DraftJudge,
    FileClassifier,
    SecretVerifier,
)
from src.pr_sentinel.phase1.tools.classifier import ClassifierResponse
from src.pr_sentinel.phase1.tools.judge import JudgeResponse
from src.pr_sentinel.phase1.tools.role_classify import RoleClassifyResponse
from src.pr_sentinel.phase1.tools.runtime_check import RuntimeChecker, RuntimeFinding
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
6. "runtime_check": args: {"logic_path": "path/to/logic_file"}
7. "judge": args: {"draft_ids": ["draft_id", ...]}
8. "finish": args: {}

Rules:
- If there are unresolved_secrets, call run_secret_verify.
- If there are unclassified_files, call run_classifier.
- If there are unmapped_logic_files, call map_tests.
- If there are pending_ast_test_checks, call ast_test_check.
- If there are pending_async_checks, call async_check.
- If there are pending_runtime_checks, call runtime_check.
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

    elif tool in ("map_tests", "ast_test_check", "async_check", "runtime_check"):
        if "path" in normalized and "logic_path" not in normalized:
            normalized["logic_path"] = normalized.pop("path")
        elif "file" in normalized and "logic_path" not in normalized:
            normalized["logic_path"] = normalized.pop("file")

    elif tool == "judge":
        if "ids" in normalized and "draft_ids" not in normalized:
            normalized["draft_ids"] = normalized.pop("ids")
        elif "draft_id" in normalized and "draft_ids" not in normalized:
            normalized["draft_ids"] = [normalized.pop("draft_id")]

    return normalized


class OllamaClient:
    """Isolated Ollama provider implementing Dispatcher and semantic Tool callers."""

    def __init__(
        self,
        base_url: str = "http://localhost:11434/v1",
        model: str = "qwen2.5-coder:7b-instruct-q3_K_M",
        timeout: float = 60.0,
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
                "You are an AppSec code reviewer for PR Sentinel. "
                "Evaluate if a detected token candidate is a REAL credential leak or a mock placeholder.\n\n"
                "Rules:\n"
                "1. A token is ONLY a dummy if it contains explicit mock words ('EXAMPLE', 'DUMMY', 'TEST', 'FAKE', 'MOCK'), sandbox prefixes (e.g. 'sk_test_'), or is located in a test/fixture file and lacks live production credentials.\n"
                "2. Standard high-entropy credentials, production tokens (such as AWS keys 'AKIA...', Google API keys 'AIza...'), and database URIs committed to source files without explicit mock strings MUST be judged as REAL credentials (is_real: true).\n"
                "3. Do not assume a key is fake simply because it is in a config file or looks short.\n"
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
                "You are a Senior Reviewer and Quality Gate for PR Sentinel.\n"
                "Evaluate the proposed PR review comment against the provided diff context.\n"
                "Respond in JSON: {\"verdict\": \"keep\"|\"drop\", \"reflection\": \"<reason>\", \"suggestion\": \"<1-sentence fix if kept>\"}.\n\n"
                "Review Rules:\n"
                "1. If this is a real defect (e.g. infinite loop, syntax error, missing await on promise before calling .json(), unclosed file, division by zero), vote 'keep'.\n"
                "2. If the added code (+) ALREADY fixes or defends against the issue (e.g. wrapped in str(), preceded by await, inside try/catch, or guarded against zero/null), this is a FALSE ALARM -> vote 'drop'.\n"
                "3. If unsure or it is a false alarm, vote 'drop'."
            )
            try:
                data = self._call_json(system_msg, prompt)
                verd = data.get("verdict", "drop")
                if verd not in ("keep", "drop"):
                    verd = "drop"
                return JudgeResponse(
                    verdict=verd,
                    reflection=str(data.get("reflection", "")),
                    suggestion=str(data.get("suggestion", "")),
                )
            except Exception as e:
                logger.warning("Ollama draft judge failed: %s", e)
                return JudgeResponse(verdict="drop", reflection="Fallback on error: dropped")

        return caller

    def get_runtime_checker(self) -> RuntimeChecker:
        """Returns caller for runtime_check tool."""
        def caller(
            file_path: str,
            diff: str,
            language: str,
            existing_findings: list[dict[str, Any]] | None = None,
        ) -> list[RuntimeFinding]:
            system_msg = (
                "You are an expert static analysis and code review engine for PR Sentinel.\n"
                "Inspect ONLY the newly added lines (+) in the provided diff for high-impact runtime bugs.\n\n"
                "Allowed bug rules:\n"
                "- runtime/missing-await: Promise returned by async call is unawaited before calling methods on it (e.g. calling .json() on unawaited promise).\n"
                "- runtime/unguarded-json-parse: JSON.parse() on external/unvalidated input without try/catch.\n"
                "- runtime/unhandled-promise: Promise chain has no .catch() and is not awaited/returned.\n"
                "- runtime/division-by-zero: Division (e.g. total / len(x)) without checking if denominator is zero.\n"
                "- runtime/type-error: Obvious type mismatch (e.g. Python string + int concatenation without str() cast).\n"
                "- runtime/undefined-name: Variable used before assignment (e.g. subtotal += x before subtotal = 0).\n"
                "- runtime/resource-leak: File handle opened (e.g. f = open(path)) without with statement or f.close().\n"
                "- runtime/const-reassign: Reassigning to a const variable (e.g. const c = 0; c += 1).\n"
                "- runtime/infinite-loop: Infinite loop where condition can never become false (e.g. while q.size() >= 0), causing process to hang.\n"
                "- runtime/null-deref: Deep nested property access on nullable object without check.\n\n"
                "Rules:\n"
                "1. ONLY flag bugs introduced in newly added lines (+). Lines starting with '-' are REMOVED code; NEVER report bugs on '-' lines!\n"
                "2. If an issue is already listed in EXISTING_FINDINGS, do NOT re-report it!\n"
                "3. Do NOT flag lines that are already safe or cast (e.g. 'Items: ' + str(count) is SAFE, do NOT flag as type-error; await api.call() is SAFE, do NOT flag as missing-await).\n"
                "4. If JSON.parse is parsing a hardcoded literal string or caught upstream, do NOT flag it.\n"
                "5. Return JSON: {\"findings\": [{\"line\": <int>, \"rule\": \"<rule>\", \"message\": \"<msg>\", \"evidence\": \"<snippet>\"}]}.\n"
                "If no runtime bugs are found, return {\"findings\": []}."
            )

            existing_str = json.dumps(existing_findings or [], indent=2)
            user_msg = (
                f"File: {file_path} (Language: {language})\n\n"
                f"EXISTING_FINDINGS (DO NOT RE-REPORT):\n{existing_str}\n\n"
                f"Diff:\n{diff}\n\n"
                "Analyze added lines (+) for runtime errors."
            )

            try:
                data = self._call_json(system_msg, user_msg)
                raw_list = data.get("findings", [])
                out = []
                for item in raw_list:
                    if isinstance(item, dict) and "line" in item and "rule" in item:
                        out.append(
                            RuntimeFinding(
                                line=int(item["line"]),
                                rule=str(item["rule"]),
                                message=str(item.get("message", "Runtime error")),
                                evidence=str(item.get("evidence", "")),
                                confidence="medium_semantic",
                            )
                        )
                return out
            except Exception as e:
                logger.warning("Ollama runtime check failed for %s: %s", file_path, e)
                return []

        return caller

    def get_test_role_evaluator(self) -> Callable:
        """Evaluator for files without direct unit tests: script vs integration_covered vs needs_unit_test."""
        def caller(file_path: str, diff: str, existing_tests: list[str]) -> dict[str, Any]:
            system_msg = (
                "You are a software test architect for PR Sentinel. "
                "Determine if a file needs an isolated unit test or if it is an operational script or integration-covered component.\n\n"
                "Categories:\n"
                "- 'script': Standalone CLI script, benchmark runner, migration script, or manual utility tool (EXEMPT from unit tests).\n"
                "- 'integration_covered': Entrypoint or framework glue covered by existing integration suites (EXEMPT from isolated unit tests).\n"
                "- 'needs_unit_test': Core business logic, algorithm, security check, or data transformation that genuinely lacks tests.\n\n"
                "Respond in JSON: {\"category\": \"script\" | \"integration_covered\" | \"needs_unit_test\", \"reason\": \"<brief>\"}."
            )
            user_msg = (
                f"File: {file_path}\n"
                f"Existing test suites in repo: {json.dumps(existing_tests)}\n"
                f"Diff preview:\n{diff[:1500]}\n"
            )
            try:
                return self._call_json(system_msg, user_msg)
            except Exception as e:
                logger.warning("Ollama test role evaluation failed for %s: %s", file_path, e)
                return {"category": "needs_unit_test", "reason": "fallback"}

        return caller

    def get_strategic_planner(self) -> Callable[[list[FileSignature]], ReviewPlan]:
        """Returns the strategic review planner caller."""
        def planner(signatures: list[FileSignature]) -> ReviewPlan:
            # Pre-filter: only candidate logic/ambiguous or hint-bearing files need triage
            candidates = [s for s in signatures if s.change_type in ("logic", "unknown") or s.risk_hint]
            if not candidates:
                return ReviewPlan(
                    runtime_check_targets=[],
                    exempt_files=[s.path for s in signatures],
                    reasons={},
                    planning_failed=False,
                )

            system_msg = (
                "You are the Strategic Code Review Planner for PR Sentinel.\n"
                "Your mission: Triage candidate files and select at most 5 high-risk files for deep runtime bug inspection (runtime_check_targets).\n\n"
                "Rules:\n"
                "1. Pick AT MOST 5 files for 'runtime_check_targets'. Never exceed 5.\n"
                "2. Prioritize: Authentication/authorization, security tokens, crypto, complex state machines, data corruption risks, or large additions in core logic.\n"
                "3. Provide a brief 1-sentence reason for each selected file in 'reasons'.\n"
                "4. Do NOT output reasons for unselected/exempted files.\n\n"
                "Respond ONLY in JSON format:\n"
                "{\n"
                '  "runtime_check_targets": ["path/to/high_risk.py"],\n'
                '  "reasons": {"path/to/high_risk.py": "Modifies auth permissions"}\n'
                "}"
            )

            signatures_payload = [
                {
                    "path": s.path,
                    "type": s.change_type,
                    "added": s.lines_added,
                    "deleted": s.lines_deleted,
                    "symbols": s.changed_symbols or s.new_symbols,
                    "imports": s.imports_added,
                    "hint": s.risk_hint,
                }
                for s in candidates
            ]

            user_msg = (
                f"Candidate Files ({len(candidates)} files):\n"
                f"{json.dumps(signatures_payload, indent=2)}\n\n"
                "Return your triage plan JSON now:\n"
                "{\n"
                '  "runtime_check_targets": ["<file1>", ...],\n'
                '  "reasons": {"<file1>": "<reason>"}\n'
                "}"
            )

            data = self._call_json(system_msg, user_msg)
            targets = data.get("runtime_check_targets", [])
            exempt = [s.path for s in signatures if s.path not in set(targets)]

            return ReviewPlan(
                runtime_check_targets=targets,
                exempt_files=exempt,
                reasons=data.get("reasons", {}),
                planning_failed=False,
            )

        return planner

    def get_tool_callers(self) -> dict[str, Callable]:
        """Convenience method returning a mapping of all LLM-backed tool callers."""
        return {
            "run_secret_verify": self.get_secret_verifier(),
            "run_classifier": self.get_file_classifier(),
            "judge": self.get_draft_judge(),
            "runtime_check": self.get_runtime_checker(),
            "map_tests": self.get_test_role_evaluator(),
            "planner": self.get_strategic_planner(),
        }
