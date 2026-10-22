import hashlib
import re
from typing import Optional

from src.pr_sentinel.models.blackboard import (
    AsyncCheckResult,
    BlackBoard,
    CommentDraft,
)
from src.pr_sentinel.phase1.tools.map_tests import extract_code_from_diff


def detect_floating_promises_ts(code: str) -> list[dict]:
    """
    Detects un-awaited async calls that lack .catch() handling in TypeScript/JavaScript.
    Returns list of findings with line number and snippet.
    """
    findings = []
    lines = code.splitlines()

    # Pattern 1: Function declarations must NOT be flagged as floating calls
    func_def_pattern = re.compile(r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\b")

    # Pattern 2: Floating async calls (calls to async methods without await or .catch)
    async_call_pattern = re.compile(
        r"(?<!await\s)\b([a-zA-Z0-9_.]*(?:[Aa]sync|[Ff]etch|save|dispatch|send|publish)[a-zA-Z0-9_]*\s*\([^;]*\))(?!\s*\.catch)"
    )

    # Pattern 3: Async callback in forEach (unawaited loop: e.g. rows.forEach(async (r) => ...))
    foreach_async_pattern = re.compile(r"\.forEach\s*\(\s*async\b")

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        # Skip comments or function definitions
        if stripped.startswith("//") or stripped.startswith("*") or func_def_pattern.match(stripped):
            continue

        # Check for unawaited async loop in forEach
        if foreach_async_pattern.search(stripped):
            findings.append({
                "line": idx,
                "call": "forEach(async ...)",
                "snippet": stripped,
            })
            continue

        # Skip lines with await
        if "await " in stripped:
            continue

        match = async_call_pattern.search(stripped)
        if match:
            findings.append({
                "line": idx,
                "call": match.group(1),
                "snippet": stripped,
            })

    return findings


def async_check(bb: BlackBoard, logic_path: str) -> dict:
    """
    Deterministically checks logic_path for unhandled async errors and floating promises.
    Refused if the language adapter does not support async_check.
    """
    logic_dict = {lf.path: lf for lf in bb.logic_files}
    if logic_path not in logic_dict:
        return {"status": "error", "error": f"Path '{logic_path}' is not a registered logic file."}

    lf = logic_dict[logic_path]
    if "async_check" not in lf.supports:
        return {"status": "error", "error": f"Language '{lf.language}' does not support async_check."}

    pr_file = next((f for f in bb.files if f.path == logic_path), None)
    diff = pr_file.diff if pr_file else ""
    clean_code = extract_code_from_diff(diff)

    findings = []
    if lf.language in ("typescript", "javascript"):
        findings = detect_floating_promises_ts(clean_code)

    # Record check completion on blackboard
    existing_check = next((c for c in bb.async_checks if c.path == logic_path), None)
    if not existing_check:
        bb.async_checks.append(AsyncCheckResult(path=logic_path, checked=True))

    # Emit drafts for detected floating promises
    for f in findings:
        fp = hashlib.sha256(f"async:{logic_path}:{f['line']}:{f['call']}".encode()).hexdigest()[:12]
        draft = CommentDraft(
            id=f"draft_async_{fp}",
            fingerprint=fp,
            path=logic_path,
            line=f["line"],
            category="unhandled_async",
            severity="blocker",
            basis="ast",
            issue=f"Potential floating promise: `{f['call']}` is not awaited and has no `.catch()` handler.",
            evidence=f"Call detected in '{logic_path}' at line {f['line']}: `{f['snippet']}`.",
            suggestion="Add `await` to wait for completion or append `.catch(...)` to handle rejections safely.",
            verdict="keep",
        )
        if not any(d.id == draft.id for d in bb.comment_drafts):
            bb.comment_drafts.append(draft)

    return {
        "status": "ok",
        "path": logic_path,
        "checked": True,
        "findings_count": len(findings),
        "findings": findings,
    }
