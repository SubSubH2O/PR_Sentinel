import logging
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field

from src.pr_sentinel.models.blackboard import BlackBoard
from src.pr_sentinel.models.state import PostedComment, PRState
from src.pr_sentinel.phase2.dedupe import reconcile_drafts_with_state
from src.pr_sentinel.phase2.renderer import (
    render_comment_body,
    render_history_leak_summary,
    render_review_summary,
)

logger = logging.getLogger("pr_sentinel.phase2")



class Phase2Output(BaseModel):
    result: Literal["CLEAN", "FINDINGS", "SILENT"]
    status_state: Literal["success", "failure", "error", "pending"]
    status_description: str
    review_summary: str = ""
    inline_comments: list[dict[str, Any]] = Field(default_factory=list)
    state: PRState


def run_phase2(
    bb: BlackBoard,
    is_phase1_completed: bool,
    state: Optional[PRState] = None,
    github_publisher: Optional[Any] = None,
) -> Phase2Output:
    """
    Executes Phase 2 post-processing:
    - Deduplicates findings against previous PR state.
    - Resolves fixed comments.
    - Renders markdown comments and review summary.
    - Determines final result (CLEAN, FINDINGS, SILENT) and commit status badge.
    - Updates persistent PR state.
    """
    current_state = state or PRState(pr_id=bb.meta.pr_id)

    # If Phase 1 failed or tripped safety fuses
    if not is_phase1_completed:
        logger.warning("Phase 1 was incomplete. Defaulting to SILENT with error status.")
        current_state.last_result = "SILENT"
        return Phase2Output(
            result="SILENT",
            status_state="error",
            status_description="Check incomplete: analysis timed out or failed.",
            state=current_state,
        )

    # Reconcile drafts with previous commit state
    touched_paths = {f.path for f in bb.files}
    new_drafts, resolved_comments = reconcile_drafts_with_state(
        bb.comment_drafts, current_state, touched_paths=touched_paths, touched_files=bb.files
    )

    # Mark resolved comments in state
    resolved_fps = {r.fingerprint for r in resolved_comments}
    for p in current_state.posted:
        if p.fingerprint in resolved_fps:
            p.status = "resolved"

    # Identify skipped/uninspected files for disclosure
    unchecked_files = [f.path for f in bb.skipped]

    # ADR-021: Detect resolved secrets that have not yet triggered a history leak advisory
    warned_history_fps = {
        p.fingerprint for p in current_state.posted
        if p.category == "secret_history_leak"
    }
    new_history_leaks = [
        r for r in resolved_comments
        if r.category == "secret" and f"history_leak:{r.fingerprint}" not in warned_history_fps
    ]

    for leak in new_history_leaks:
        current_state.posted.append(
            PostedComment(
                fingerprint=f"history_leak:{leak.fingerprint}",
                path=leak.path,
                line=leak.line,
                category="secret_history_leak",
                status="warned",
            )
        )

    open_blockers = [p for p in current_state.posted if p.status == "open" and p.severity == "blocker"]
    open_warnings = [p for p in current_state.posted if p.status == "open" and p.severity == "warning"]
    remaining_open_fps = {p.fingerprint for p in current_state.posted if p.status == "open"}

    # Result logic determination (ADR-022: Pure Advisory Model - status_state is always 'success' on review completion)
    if new_drafts:
        result: Literal["CLEAN", "FINDINGS", "SILENT"] = "FINDINGS"
        status_state: Literal["success", "failure", "error", "pending"] = "success"

        # Render comments
        rendered_inline = []
        for draft in new_drafts:
            body = render_comment_body(draft)
            rendered_inline.append({
                "path": draft.path,
                "line": draft.line,
                "body": body,
            })
            # Track newly posted comments in state with severity
            current_state.posted.append(
                PostedComment(
                    fingerprint=draft.fingerprint,
                    path=draft.path,
                    line=draft.line,
                    category=draft.category,
                    severity=draft.severity,
                    status="open",
                )
            )

        # Recalculate after adding new drafts
        open_blockers = [p for p in current_state.posted if p.status == "open" and p.severity == "blocker"]
        open_warnings = [p for p in current_state.posted if p.status == "open" and p.severity == "warning"]

        if open_blockers:
            status_desc = f"PR Sentinel: Review complete — {len(open_blockers)} critical issue(s) posted."
        else:
            status_desc = f"PR Sentinel: Review complete — {len(open_warnings)} suggestion(s) posted."

        summary_body = render_review_summary(result, len(new_drafts), unchecked_files, drafts=new_drafts)

    elif new_history_leaks:
        # ADR-021: Secret removed from diff -> post advisory warning without blocking merge
        result = "FINDINGS"
        status_state = "success"
        status_desc = "PR Sentinel: Passed with security advisory (secret in Git history)."
        rendered_inline = []
        summary_body = render_history_leak_summary([l.path for l in new_history_leaks])

    elif remaining_open_fps:
        # No new comments, but previously reported issues are still open
        result = "SILENT"
        status_state = "success"
        if open_blockers:
            status_desc = f"PR Sentinel: {len(open_blockers)} critical issue(s) still open."
        else:
            status_desc = f"PR Sentinel: {len(open_warnings)} open suggestion(s) remain."
        rendered_inline = []
        summary_body = ""

    elif warned_history_fps:
        # Previous history advisory already warned; keep silent on repeat push
        result = "SILENT"
        status_state = "success"
        status_desc = "PR Sentinel: All checks passed (with prior security advisory)."
        rendered_inline = []
        summary_body = ""

    elif current_state.last_result == "CLEAN":
        # Already clean on a previous commit; stay silent on repeat push
        result = "SILENT"
        status_state = "success"
        status_desc = "PR Sentinel: All checks passed (clean)."
        rendered_inline = []
        summary_body = ""

    else:
        # Newly clean PR
        result = "CLEAN"
        status_state = "success"
        status_desc = "PR Sentinel: All checks passed (clean)."
        rendered_inline = []
        summary_body = render_review_summary(result, 0, [])



    current_state.last_result = result

    output = Phase2Output(
        result=result,
        status_state=status_state,
        status_description=status_desc,
        review_summary=summary_body,
        inline_comments=rendered_inline,
        state=current_state,
    )

    # If publisher is injected (e.g. GitHub client in production or test)
    if github_publisher:
        try:
            github_publisher(output, bb.meta)
        except Exception as e:
            logger.exception("Error publishing to GitHub: %s", e)

    return output
