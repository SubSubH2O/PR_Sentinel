from typing import Callable, Literal, Optional
from pydantic import BaseModel, Field

from src.pr_sentinel.models.blackboard import BlackBoard


class JudgeResponse(BaseModel):
    verdict: Literal["keep", "drop"]
    reflection: str = Field(default="", description="Audit reason for keep/drop")


def judge(
    bb: BlackBoard,
    draft_ids: list[str],
    llm_caller: Optional[Callable[[str], JudgeResponse]] = None,
) -> dict:
    """
    Evaluates LLM-generated drafts with a binary verdict ('keep' | 'drop').
    Bias rule: unsure means 'drop'.
    """
    if not draft_ids:
        return {"status": "error", "error": "No draft IDs provided for judging."}

    draft_map = {d.id: d for d in bb.comment_drafts}
    missing_ids = [did for did in draft_ids if did not in draft_map]
    if missing_ids:
        return {"status": "error", "error": f"Unknown draft ID(s): {', '.join(missing_ids)}."}

    results = []

    for did in draft_ids:
        draft = draft_map[did]
        # Only LLM drafts require a judge verdict, but judge can be applied to any draft
        prompt = (
            f"Draft ID: {draft.id}\n"
            f"File: {draft.path}:{draft.line}\n"
            f"Category: {draft.category}\n"
            f"Issue: {draft.issue}\n"
            f"Evidence: {draft.evidence}\n\n"
            "Evaluate whether this comment represents a real, actionable defect that helps the developer. "
            "Verdict must be 'keep' or 'drop'. If unsure, drop."
        )

        if llm_caller:
            try:
                resp = llm_caller(prompt)
            except Exception:
                resp = JudgeResponse(verdict="drop", reflection="Judge failed; defaulted to drop")
        else:
            resp = JudgeResponse(verdict="drop", reflection="Default fallback without judge LLM")

        draft.verdict = resp.verdict
        results.append({
            "id": did,
            "verdict": resp.verdict,
            "reflection": resp.reflection,
        })

    return {"status": "ok", "verdicts": results}
