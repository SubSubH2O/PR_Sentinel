from src.pr_sentinel.models.blackboard import BlackBoard, FindingRecord

SEVERITY_ICONS = {
    "blocker": "🔴",
    "warning": "🟡",
    "info": "🔵",
}

SEVERITY_ORDER = {
    "blocker": 0,
    "warning": 1,
    "info": 2,
}


def render_pr_summary(blackboard: BlackBoard) -> str:
    """
    Renders a compact, point-form Markdown review summary from a completed Blackboard.
    Clean, skimmable, and free of bulky horizontal table wrapping.
    """
    # Separate file-anchored confirmed findings from global advisories
    file_confirmed = [f for file in blackboard.files.values() for f in file.findings if f.final_status == "CONFIRMED"]
    global_confirmed = [f for f in blackboard.global_findings if f.final_status == "CONFIRMED"]

    total_files = len(blackboard.files)
    code_files = sum(1 for f in blackboard.files.values() if f.review_status != "SKIPPED")
    skipped_files = total_files - code_files

    # 1. Clean PR (0 Confirmed Issues)
    if not file_confirmed and not global_confirmed:
        return (
            "### ✅ PR Sentinel: All checks passed (Clean)\n\n"
            f"* Inspected {total_files} file(s) ({code_files} code, {skipped_files} skipped).\n"
            "* Zero leaked credentials or runtime defects detected."
        )

    # 2. Issues Detected
    lines: list[str] = []
    total_issues = len(file_confirmed) + len(global_confirmed)
    lines.append(f"### ⚠️ PR Sentinel: {total_issues} issue(s) detected\n")

    # Sort file findings: blockers first, then warnings
    sorted_findings = sorted(
        file_confirmed,
        key=lambda f: (SEVERITY_ORDER.get(f.severity, 99), f.file, f.line),
    )

    for finding in sorted_findings:
        icon = SEVERITY_ICONS.get(finding.severity, "⚠️")
        sev_label = finding.severity.capitalize()
        location = f"`{finding.file}:{finding.line}`"
        lines.append(f"* {icon} **[{sev_label}]** {location} — {finding.accusation}")

        if finding.actionable_fix:
            lines.append(f"  * *Fix*: {finding.actionable_fix}")

    # Render global / PR-level findings (e.g. secret history leaks)
    for gf in global_confirmed:
        icon = SEVERITY_ICONS.get(gf.severity, "⚠️")
        sev_label = gf.severity.capitalize()
        lines.append(f"* {icon} **[{sev_label}]** Git Commit History — {gf.accusation}")
        if gf.actionable_fix:
            lines.append(f"  * *Fix*: {gf.actionable_fix}")

    lines.append(f"\n---\n*Inspected {total_files} file(s) ({code_files} code, {skipped_files} skipped).*")
    return "\n".join(lines)


def compute_commit_status(blackboard: BlackBoard) -> dict[str, str]:
    """
    Computes GitHub Commit Status check payload.
    Advisory model: always reports state='success' so automated reviews never block emergency merges,
    while description surfaces accurate blocker / warning tallies.
    """
    confirmed = blackboard.confirmed_findings
    blockers = sum(1 for f in confirmed if f.severity == "blocker")
    warnings = sum(1 for f in confirmed if f.severity != "blocker")

    if blockers > 0:
        desc = f"PR Sentinel: Review complete — {blockers} critical issue(s) posted"
    elif warnings > 0:
        desc = f"PR Sentinel: Review complete — {warnings} suggestion(s) posted"
    else:
        desc = "PR Sentinel: All checks passed (clean)"

    return {
        "state": "success",
        "context": "pr-sentinel/review",
        "description": desc,
    }
