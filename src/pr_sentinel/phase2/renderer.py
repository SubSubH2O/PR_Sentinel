from src.pr_sentinel.models.blackboard import CommentDraft

SEVERITY_BADGES = {
    "blocker": "🔴 **BLOCKER**",
    "warning": "⚠️ **WARNING**",
    "info": "ℹ️ **INFO**",
}


def render_comment_body(draft: CommentDraft) -> str:
    """
    Renders an inline review comment from the deterministic template.
    Always embeds the hidden HTML fingerprint marker at the bottom.
    """
    badge = SEVERITY_BADGES.get(draft.severity, "⚠️ **NOTICE**")
    
    parts = [
        f"{badge}: {draft.issue}",
        "",
        f"**Evidence:** {draft.evidence}",
    ]

    if draft.suggestion:
        parts.extend([
            "",
            f"**Recommendation:** {draft.suggestion}",
        ])

    # Invisible marker for state reconstruction and deduplication
    parts.extend([
        "",
        f"<!-- prbot:fp={draft.fingerprint} -->",
    ])

    return "\n".join(parts)


def render_review_summary(
    result: str,
    new_comments_count: int,
    unchecked_files: list[str],
) -> str:
    """
    Renders the top-level PR review summary body.
    Includes ADR-019 audit disclosure footer if unchecked or failed files exist.
    """
    if result == "CLEAN":
        return "### 🟢 PR Sentinel: Clean Pull Request\nAll automated checks passed with zero findings."

    lines = [
        "### 🛡️ PR Sentinel Review",
        f"Identified **{new_comments_count}** new finding(s) requiring attention.",
    ]

    # ADR-019: Disclosure footer when findings exist and some files were unchecked/skipped
    if unchecked_files:
        files_formatted = ", ".join(f"`{f}`" for f in unchecked_files)
        lines.extend([
            "",
            f"> ⚠️ **Notice:** Automated checks were incomplete or skipped for: {files_formatted}. Please review these files manually.",
        ])

    return "\n".join(lines)
