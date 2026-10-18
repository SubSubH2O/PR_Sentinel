from src.pr_sentinel.models.blackboard import CommentDraft
from src.pr_sentinel.models.state import PostedComment, PRState


def reconcile_drafts_with_state(
    drafts: list[CommentDraft],
    state: PRState,
) -> tuple[list[CommentDraft], list[PostedComment]]:
    """
    Reconciles current active comment drafts against previously posted state.
    
    Returns:
        (new_drafts_to_post, previously_open_comments_now_resolved)
    """
    # Only consider drafts that weren't dropped by judge or role classifier
    active_drafts = [d for d in drafts if d.verdict != "drop"]
    active_draft_map = {d.fingerprint: d for d in active_drafts}

    open_posted = {p.fingerprint: p for p in state.posted if p.status == "open"}

    # 1. New drafts that have never been posted or are not currently open
    new_drafts_to_post = [
        d for d in active_drafts
        if d.fingerprint not in open_posted
    ]

    # 2. Existing open comments whose issue is no longer present in active drafts (fixed!)
    resolved_comments = [
        posted for fp, posted in open_posted.items()
        if fp not in active_draft_map
    ]

    return new_drafts_to_post, resolved_comments
