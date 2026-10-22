from typing import Callable, Literal, Optional
from pydantic import BaseModel, Field

from src.pr_sentinel.models.blackboard import BlackBoard


class RoleClassifyResponse(BaseModel):
    role: Literal["consumer", "supplier", "unknown"]
    reflection: str = Field(default="", description="Audit explanation for role classification")


def role_classify(
    bb: BlackBoard,
    finding_ids: list[str],
    llm_caller: Optional[Callable[[str], RoleClassifyResponse]] = None,
) -> dict:
    """
    Classifies enclosing function of an async candidate into 'consumer' vs 'supplier'.
    Bias rule: unsure/unknown means 'supplier' (silent; no warning posted).
    """
    if not finding_ids:
        return {"status": "error", "error": "No finding IDs provided for role classification."}

    draft_map = {d.id: d for d in bb.comment_drafts if d.category == "unhandled_async"}
    results = []

    for fid in finding_ids:
        draft = draft_map.get(fid)
        if not draft:
            results.append({"id": fid, "status": "error", "error": "Draft not found"})
            continue

        prompt = (
            f"File: {draft.path}:{draft.line}\n"
            f"Issue: {draft.issue}\n"
            f"Evidence: {draft.evidence}\n\n"
            "Is the enclosing function a 'consumer' (e.g., HTTP route handler, event listener, cron job, UI callback) "
            "or a 'supplier' (e.g., utility function, library method intended for callers to await)?\n"
            "If unsure, classify as 'supplier'."
        )

        if llm_caller:
            try:
                resp = llm_caller(prompt)
            except Exception:
                resp = RoleClassifyResponse(role="supplier", reflection="LLM call failed; defaulted to supplier")
        else:
            resp = RoleClassifyResponse(role="supplier", reflection="Default fallback without LLM")

        # Bias rule: unsure or supplier means we drop the draft (silent)
        if resp.role != "consumer":
            draft.verdict = "drop"
        else:
            draft.verdict = "keep"

        results.append({
            "id": fid,
            "role": resp.role,
            "verdict": draft.verdict,
            "reflection": resp.reflection,
        })

    return {"status": "ok", "classifications": results}
