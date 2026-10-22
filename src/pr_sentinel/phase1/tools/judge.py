from typing import Callable, Literal, Optional
from pydantic import BaseModel, Field

from src.pr_sentinel.models.blackboard import BlackBoard


class JudgeResponse(BaseModel):
    verdict: Literal["keep", "drop"]
    reflection: str = Field(default="", description="Audit reason for keep/drop")
    suggestion: str = Field(default="", description="Optional actionable fix suggestion if kept")


def _extract_diff_context(diff: str, target_line: int, window: int = 30) -> str:
    """Extracts the file diff or a hunk window around target_line."""
    lines = diff.splitlines()
    if len(lines) <= 200:
        return diff
    start = max(0, target_line - window)
    end = min(len(lines), target_line + window)
    return "\n".join(lines[start:end])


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
        pr_file = next((f for f in bb.files if f.path == draft.path), None)
        diff_context = _extract_diff_context(pr_file.diff, draft.line) if pr_file and pr_file.diff else "(no diff available)"

        prompt = (
            f"Draft ID: {draft.id}\n"
            f"File: {draft.path}:{draft.line}\n"
            f"Category: {draft.category}\n"
            f"Issue: {draft.issue}\n"
            f"Evidence: {draft.evidence}\n\n"
            f"Surrounding Diff Context:\n```\n{diff_context}\n```\n\n"
            "CRITICAL REVIEW INSTRUCTIONS:\n"
            "Evaluate whether the newly added code (+) STILL contains an active defect.\n"
            "1. If the newly added line (+) ALREADY contains the fix or safe code (e.g. wrapped in str(), preceded by await, inside try/catch, or guarded against zero/null), this is a FALSE ALARM -> vote 'drop'.\n"
            "2. ONLY vote 'keep' if the newly added line (+) is CURRENTLY broken and will crash at runtime.\n"
            "3. If unsure, vote 'drop'.\n"
            "4. If keep, provide a concise 1-sentence fix suggestion."
        )

        if llm_caller:
            try:
                resp = llm_caller(prompt)
            except Exception:
                resp = JudgeResponse(verdict="drop", reflection="Judge failed; defaulted to drop")
        else:
            resp = JudgeResponse(verdict="drop", reflection="Default fallback without judge LLM")

        draft.verdict = resp.verdict
        if resp.suggestion and not draft.suggestion:
            draft.suggestion = resp.suggestion

        results.append({
            "id": did,
            "verdict": resp.verdict,
            "reflection": resp.reflection,
            "suggestion": resp.suggestion,
        })

    return {"status": "ok", "verdicts": results}

