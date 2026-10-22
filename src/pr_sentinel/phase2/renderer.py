from typing import Optional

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
    drafts: Optional[list[CommentDraft]] = None,
) -> str:
    """Renders the top-level PR review summary body with consolidated findings table.
    Includes ADR-019 audit disclosure footer if unchecked or failed files exist.
    """
    if result == "CLEAN":
        lines = [
            "### 🛡️ PR Sentinel Review: Clean Pull Request ✅",
            "",
            "All automated checks passed! No defects, exposed credentials, or runtime issues were detected.",
        ]
    else:
        lines = [
            "### 🛡️ PR Sentinel Review",
            f"Identified **{new_comments_count}** new finding(s) requiring attention.",
            "",
        ]
        if drafts:
            lines.extend([
                "| Severity | Category | Location | Issue |",
                "| :--- | :--- | :--- | :--- |",
            ])
            for d in drafts:
                sev_icon = "🛑" if d.severity == "blocker" else ("⚠️" if d.severity == "warning" else "ℹ️")
                loc = f"`{d.path}#L{d.line}`"
                cat = d.category.replace("_", " ").title()
                issue = d.issue.replace("|", "/")
                lines.append(f"| {sev_icon} {d.severity.upper()} | {cat} | {loc} | {issue} |")
            lines.append("")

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

