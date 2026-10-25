from typing import Any, Callable
from src.pr_sentinel.adapters.scope import extract_symbol_definition
from src.pr_sentinel.llm.client import LLMClient
from src.pr_sentinel.models.blackboard import DefenseRecord, FindingRecord

MAX_EXTERNAL_FILES = 2

DEFENDER_SYSTEM_PROMPT = """You are the Code Defense Advocate representing the PR author.
An adversarial reviewer has accused a line of code of having a defect.

Your job is to rigorously inspect the provided enclosing code scope to determine if the accusation is valid:
1. Look for defensive guards: early returns, null checks, default values, or try/except blocks.
2. Check type signatures or decorators that enforce validation before this code executes.
3. If the code is actually safe and the reviewer missed the guard, REFUTE the accusation with concrete evidence.
4. If accused of a null pointer or null dereference, check whether the value is actually dereferenced with a member access or method call. If it is merely assigned to a variable without being dereferenced, REFUTE because storing a null value in a variable does not crash.
5. If the code is genuinely broken and unprotected, be honest and CONCEDE the defect. Do NOT invent fake excuses.

OUTPUT FORMAT (JSON):
{
  "status": "REFUTED" | "CONCEDED",
  "rebuttal": "<Detailed explanation citing specific line numbers; use single quotes for code snippets>",
  "actionable_fix": "<Concise 1-sentence code fix if CONCEDED, else null>"
}
IMPORTANT: Do not use unescaped double quotes inside text strings.
"""


def read_external_symbol(
    module_path: str,
    symbol_name: str,
    file_fetcher: Callable[[str], str | None],
    session_state: dict[str, Any],
) -> dict[str, Any]:
    """
    Defender Tool: Fetches an external dependency file and extracts strictly the target symbol definition.
    Enforces a hard circuit breaker of MAX_EXTERNAL_FILES per PR review run.
    """
    fetched_files: list[str] = session_state.setdefault("external_files_fetched", [])

    if module_path not in fetched_files:
        if len(fetched_files) >= MAX_EXTERNAL_FILES:
            return {
                "status": "error",
                "message": f"Circuit breaker tripped: Maximum {MAX_EXTERNAL_FILES} external files allowed per PR review.",
                "file": module_path,
                "symbol": symbol_name,
            }
        fetched_files.append(module_path)

    content = file_fetcher(module_path)
    if content is None:
        return {
            "status": "error",
            "message": f"Could not retrieve external file: {module_path}",
            "file": module_path,
            "symbol": symbol_name,
        }

    symbol_code = extract_symbol_definition(module_path, content, symbol_name)
    return {
        "status": "success",
        "file": module_path,
        "symbol": symbol_name,
        "code": symbol_code,
    }


def defend_finding(
    llm_client: LLMClient,
    finding: FindingRecord,
    scope_snippet: str,
) -> DefenseRecord:
    """
    Layer 3: Defender (Author Agent)
    Evaluates the accusation using the pre-injected Tree-sitter AST scope and returns a DefenseRecord.
    """
    user_prompt = f"""File: {finding.file}
Accused Line: {finding.line}
Category: {finding.category}
Accusation: {finding.accusation}

Enclosing Code Scope:
```
{scope_snippet}
```

Can you defend this code against the accusation?
"""
    messages = [
        {"role": "system", "content": DEFENDER_SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]

    response = llm_client.chat_json(messages)

    status_str = response.get("status", "CONCEDED").upper()
    status = "REFUTED" if status_str == "REFUTED" else "CONCEDED"
    rebuttal = response.get("rebuttal") or "Evaluation complete."
    actionable_fix = response.get("actionable_fix")

    return DefenseRecord(
        rebuttal=rebuttal,
        status=status,
        actionable_fix=actionable_fix if status == "CONCEDED" else None,
        external_files_inspected=[],
    )
