import hashlib
import logging
from typing import Any
from src.pr_sentinel.guards.null_safety import verify_null_dereference
from src.pr_sentinel.llm.client import LLMClient
from src.pr_sentinel.models.blackboard import FindingRecord

logger = logging.getLogger("pr_sentinel.layer2_reviewer")

REVIEWER_SYSTEM_PROMPT = """You are an Adversarial Code Reviewer (Prosecutor).
Your job is to scan unified diff additions (+) for serious, objective defects.

FOCUS EXCLUSIVELY ON THESE DEFECT CATEGORIES:
1. Runtime Crashes: Null / None dereference, unhandled exceptions, missing dictionary keys, division by zero.
2. Concurrency & Async Bugs: Unawaited async promises (floating promises in route handlers), unhandled promise rejections, race conditions.
3. Resource Leaks: Unclosed file descriptors, database connection pool exhaustion, missing cleanup in try/finally.
4. Collection & Loop Invariants: Mutating or deleting from a collection (dict, list, set) while iterating over it (e.g. `del d[k]` or `items.remove(x)` in a loop causing RuntimeError: dictionary changed size during iteration / ConcurrentModificationException), off-by-one boundary errors, and infinite recursion.

STRICT NEGATIVE CONSTRAINTS (ZERO-NOISE RULE):
- NEVER comment on code style, indentation, variable naming, or comments.
- NEVER suggest theoretical clean-code or refactoring patterns if the current code works.
- NEVER flag intentional test dummy code or test files.
- NEVER flag assigning or storing a potentially null or missing value into a variable or constant unless the code directly accesses a member, property, or method on it. Storing a null value in a variable is valid and safe.
- NEVER accuse a function or method call of missing `await` or returning an unhandled promise unless the function is explicitly declared as `async` or returning a Promise within the provided file. NEVER speculate on the return types of external imports.
- ONLY flag defects that will cause real production crashes, leaks, or data loss.

OUTPUT FORMAT (JSON):
{
  "findings": [
    {
      "line": <1-based line number in target file>,
      "category": "runtime_error" | "concurrency" | "resource_leak",
      "accusation": "<Specific 1-2 sentence explanation of why this code fails at runtime>",
      "variable_name": "<name of variable if accusing null dereference, else null>",
      "dereference_line": <1-based line number where member/method is called on it, or null>
    }
  ]
}
If no serious defects are found, return {"findings": []}.
"""


def parse_diff_added_lines(diff_str: str) -> set[int]:
    """Extracts 1-based target file line numbers for additions (+) in a unified diff."""
    added_lines: set[int] = set()
    curr_line = 0
    for line in diff_str.splitlines():
        if line.startswith("@@"):
            try:
                # Format: @@ -start,len +start,len @@
                parts = line.split("+")[1].split(" ")[0].split(",")
                curr_line = int(parts[0])
            except (IndexError, ValueError):
                continue
        elif line.startswith("+") and not line.startswith("+++"):
            added_lines.add(curr_line)
            curr_line += 1
        elif not line.startswith("-"):
            curr_line += 1
    return added_lines


def review_file_diff(
    llm_client: LLMClient,
    file_path: str,
    diff: str,
    full_content: str = "",
) -> list[FindingRecord]:
    """
    Layer 2: Reviewer (Prosecutor Agent)
    Scans a non-skipped file diff for runtime defects and returns candidate findings with status NEEDS_DEFENSE.
    """
    if not diff or not diff.strip():
        return []

    diff_lines = parse_diff_added_lines(diff)
    if not diff_lines:
        logger.info(f"🔍 [Reviewer] {file_path}: 0 added lines in diff (deletion-only) -> skipping scan")
        return []

    user_prompt = f"""File: {file_path}

Diff:
```
{diff}
```
"""
    messages = [
        {"role": "system", "content": REVIEWER_SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]

    response = llm_client.chat_json(messages)
    raw_findings = response.get("findings", [])
    if not isinstance(raw_findings, list):
        return []

    results: list[FindingRecord] = []
    for i, item in enumerate(raw_findings):
        line = int(item.get("line") or 1)
        category = item.get("category") or "runtime_error"
        accusation = item.get("accusation") or "Potential defect detected"
        variable_name = item.get("variable_name")
        deref_line_raw = item.get("dereference_line")
        deref_line = int(deref_line_raw) if deref_line_raw and str(deref_line_raw).isdigit() else None

        # Guard: Finding line must be an addition in the unified diff
        if line not in diff_lines:
            logger.info(f"🛡️ [Reviewer] Dropped finding on {file_path}:{line}: line is not an addition in diff")
            continue

        # Deterministic Guard: Filter speculative null/type dereference findings
        DEREF_KEYWORDS = (
            "null",
            "none",
            "nil",
            "undefined",
            "object",
            "typeerror",
            "dereference",
            "member",
            "property",
        )
        is_deref_accusation = any(k in accusation.lower() for k in DEREF_KEYWORDS)
        if is_deref_accusation:
            valid, drop_reason = verify_null_dereference(
                file_path=file_path,
                file_content=full_content,
                variable_name=variable_name,
                dereference_line=deref_line,
                diff_lines=diff_lines,
            )
            if not valid:
                logger.info(
                    f"🛡️ [NullSafetyGuard] Dropped finding on {file_path}:{line} (reason={drop_reason})"
                )
                continue

        finding_id = hashlib.sha256(f"{file_path}:{line}:{category}:{accusation}".encode()).hexdigest()[:10]

        results.append(
            FindingRecord(
                id=f"f_{finding_id}",
                file=file_path,
                line=int(line),
                category=category,
                source_layer="layer2_reviewer",
                accusation=accusation,
                final_status="NEEDS_DEFENSE",
            )
        )

    return results
