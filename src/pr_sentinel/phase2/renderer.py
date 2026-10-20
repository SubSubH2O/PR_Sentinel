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
        f"<!-- prbot:fp={draft.fingerprint};cat={draft.category};sev={draft.severity};status=open -->",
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


def render_history_leak_summary(leaked_paths: list[str]) -> str:
    """
    Renders top-level review summary when a secret was removed from the diff but remains in Git history.
    """
    files_formatted = ", ".join(f"`{p}`" for p in set(leaked_paths))
    return (
        "### ⚠️ PR Sentinel: Security Advisory\n"
        f"A credential previously committed to {files_formatted} was removed from the diff, "
        "but remains accessible in earlier commits in the Git history.\n\n"
        "**Action Required:**\n"
        "- If this was a live or sensitive credential, **revoke and rotate it immediately**.\n"
        "- Consider rewriting Git history (e.g. `git rebase` / squash) to eliminate the credential from the branch."
    )

