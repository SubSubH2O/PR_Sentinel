from pathlib import Path
from src.pr_sentinel.models.blackboard import CommentDraft, PRFile
from src.pr_sentinel.models.state import PostedComment, PRState


def reconcile_drafts_with_state(
    drafts: list[CommentDraft],
    state: PRState,
    touched_paths: set[str] | None = None,
    touched_files: list[PRFile] | None = None,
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
    # CRITICAL:
    # - Code bugs: only resolved if the source file was touched in this commit.
    # - Missing tests: resolved if the source file was touched OR a matching test file was added/modified.
    resolved_comments = []
    effective_paths = touched_paths or set()
    files_list = touched_files or []

    for fp, posted in open_posted.items():
        is_code_resolved = (touched_paths is None or posted.path in effective_paths) and fp not in active_draft_map
        is_test_resolved = False

        if posted.category == "missing_test":
            logic_stem = Path(posted.path).stem.lower()
            # Check touched test files by path naming
            name_matched = any(
                ("test" in p.lower() or "spec" in p.lower()) and logic_stem in Path(p).stem.lower()
                for p in effective_paths
            )
            # Check touched test files by diff imports
            import_matched = any(
                ("test" in f.path.lower() or "spec" in f.path.lower()) and f.diff and logic_stem in f.diff.lower()
                for f in files_list
            )
            is_test_resolved = name_matched or import_matched

        if is_code_resolved or is_test_resolved:
            resolved_comments.append(posted)

    return new_drafts_to_post, resolved_comments


