import hashlib
from typing import Any
from src.pr_sentinel.llm.client import LLMClient
from src.pr_sentinel.models.blackboard import FindingRecord

REVIEWER_SYSTEM_PROMPT = """You are an Adversarial Code Reviewer (Prosecutor).
Your job is to scan unified diff additions (+) for serious, objective defects.

FOCUS EXCLUSIVELY ON THESE DEFECT CATEGORIES:
1. Runtime Crashes: Null / None dereference, unhandled exceptions, missing dictionary keys, division by zero.
2. Concurrency & Async Bugs: Unawaited async promises (floating promises in route handlers), unhandled promise rejections, race conditions.
3. Resource Leaks: Unclosed file descriptors, database connection pool exhaustion, missing cleanup in try/finally.
4. Logic Invariants: Critical boundary condition errors (off-by-one errors that crash loops or truncate data).

STRICT NEGATIVE CONSTRAINTS (ZERO-NOISE RULE):
- NEVER comment on code style, indentation, variable naming, or comments.
- NEVER suggest theoretical clean-code or refactoring patterns if the current code works.
- NEVER flag intentional test dummy code or test files.
- ONLY flag defects that will cause real production crashes, leaks, or data loss.

OUTPUT FORMAT (JSON):
{
  "findings": [
    {
      "line": <1-based line number in target file>,
      "category": "runtime_error" | "concurrency" | "resource_leak",
      "severity": "blocker" | "warning",
      "accusation": "<Specific 1-2 sentence explanation of why this code fails at runtime>"
    }
  ]
}
If no serious defects are found, return {"findings": []}.
"""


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
        line = item.get("line") or 1
        category = item.get("category") or "runtime_error"
        severity = item.get("severity") or "warning"
        accusation = item.get("accusation") or "Potential defect detected"

        finding_id = hashlib.sha256(f"{file_path}:{line}:{category}:{accusation}".encode()).hexdigest()[:10]

        results.append(
            FindingRecord(
                id=f"f_{finding_id}",
                file=file_path,
                line=int(line),
                category=category,
                severity=severity if severity in ("blocker", "warning", "info") else "warning",
                source_layer="layer2_reviewer",
                accusation=accusation,
                final_status="NEEDS_DEFENSE",
            )
        )

    return results
