import hashlib
from typing import Any, Callable, Optional, Protocol
from pydantic import BaseModel

from src.pr_sentinel.models.blackboard import (
    BlackBoard,
    CommentDraft,
    RuntimeCheckResult,
)


class RuntimeFinding(BaseModel):
    line: int
    rule: str
    message: str
    evidence: str = ""
    severity: str = "high"
    confidence: str = "medium_semantic"  # "high_deterministic" or "medium_semantic"


class RuntimeChecker(Protocol):
    """Protocol for semantic runtime error inspection."""
    def __call__(
        self,
        file_path: str,
        diff: str,
        language: str,
        existing_findings: list[dict[str, Any]] | None = None,
    ) -> list[RuntimeFinding]: ...



def normalize_severity(sev: str) -> str:
    s = (sev or "").lower()
    if s in ("critical", "high", "blocker"):
        return "blocker"
    elif s in ("medium", "warning", "warn"):
        return "warning"
    return "info"


def runtime_check(
    bb: BlackBoard,
    logic_path: str,
    checker: Optional[RuntimeChecker] = None,
    llm_caller: Optional[RuntimeChecker] = None,
) -> dict[str, Any]:
    """Inspects a logic file for runtime errors via two-tier hybrid check.

    Injects already known findings for deduplication, and routes high-confidence
    deterministic findings directly (bypassing judge) while leaving semantic
    proposals for subsequent verification by judge.
    """
    active_checker = checker or llm_caller
    logic_dict = {lf.path: lf for lf in bb.logic_files}
    if logic_path not in logic_dict:
        return {"status": "error", "error": f"Path '{logic_path}' is not a registered logic file."}

    pr_file = next((f for f in bb.files if f.path == logic_path), None)
    if not pr_file:
        return {"status": "error", "error": f"File '{logic_path}' not found on blackboard."}

    diff = pr_file.diff
    language = pr_file.language if pr_file.language != "unknown" else logic_dict[logic_path].language

    # Collect already-known findings on this file for prompt deduplication
    existing_findings = [
        {"line": d.line, "rule": d.rule, "category": d.category}
        for d in bb.comment_drafts
        if d.path == logic_path
    ]

    findings: list[RuntimeFinding] = []
    if active_checker:
        findings = active_checker(
            file_path=logic_path,
            diff=diff,
            language=language,
            existing_findings=existing_findings,
        )

    # Record check completion on blackboard
    existing_check = next((c for c in bb.runtime_checks if c.path == logic_path), None)
    if not existing_check:
        bb.runtime_checks.append(RuntimeCheckResult(path=logic_path, checked=True))

    new_drafts = []
    for f in findings:
        fp = hashlib.sha256(f"runtime:{logic_path}:{f.line}:{f.rule}".encode()).hexdigest()[:12]
        # Dual-track validation: high_deterministic bypasses judge, medium_semantic awaits judge
        verdict = "keep" if f.confidence == "high_deterministic" else None
        basis = "static" if f.confidence == "high_deterministic" else "llm"
        severity = normalize_severity(f.severity)

        draft = CommentDraft(
            id=f"draft_runtime_{fp}",
            fingerprint=fp,
            path=logic_path,
            line=f.line,
            category="runtime_error",
            severity=severity,
            basis=basis,
            issue=f.message,
            evidence=f.evidence or f"Detected {f.rule} at line {f.line}.",
            rule=f.rule,
            verdict=verdict,
        )
        if not any(d.fingerprint == draft.fingerprint for d in bb.comment_drafts):
            bb.comment_drafts.append(draft)
            new_drafts.append(draft.id)

    return {
        "status": "ok",
        "path": logic_path,
        "checked": True,
        "findings_count": len(findings),
        "new_drafts": new_drafts,
        "findings": [f.model_dump() for f in findings],
    }
