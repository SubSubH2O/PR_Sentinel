from src.pr_sentinel.models.blackboard import BlackBoard


def compute_verdict(blackboard: BlackBoard) -> str:
    """
    Computes binary review verdict:
    - 'clean': all files are verified clean or skipped (0 issues).
    - 'warning': 1 or more files have confirmed findings or advisories.
    """
    if len(blackboard.confirmed_findings) > 0 or len(blackboard.global_findings) > 0:
        return "warning"
    return "clean"


def render_pr_summary(blackboard: BlackBoard) -> str:
    """
    Renders a clean, minimal Markdown summary:
    - If all files are clean: a single clean line.
    - If any file has warnings: a concise point-form list of findings and fixes.
    """
    file_confirmed = [f for file in blackboard.files.values() for f in file.findings if f.final_status == "CONFIRMED"]
    global_confirmed = [f for f in blackboard.global_findings if f.final_status == "CONFIRMED"]

    # 1. Clean PR (Every file is clean or skipped)
    if not file_confirmed and not global_confirmed:
        return "### ✅ PR Sentinel: All checks passed (Clean)"

    # 2. Issues Detected
    lines: list[str] = ["### ⚠️ PR Sentinel: Issues detected\n"]

    for finding in file_confirmed:
        lines.append(f"* `{finding.file}:{finding.line}` — {finding.accusation}")
        if finding.actionable_fix:
            lines.append(f"  * *Fix*: {finding.actionable_fix}")

    for gf in global_confirmed:
        lines.append(f"* Git Commit History — {gf.accusation}")
        if gf.actionable_fix:
            lines.append(f"  * *Fix*: {gf.actionable_fix}")

    return "\n".join(lines)


def compute_commit_status(blackboard: BlackBoard) -> dict[str, str]:
    """
    Computes GitHub Commit Status check payload.
    Advisory model: always reports state='success' so reviews never block merges.
    """
    verdict = compute_verdict(blackboard)
    total_issues = len(blackboard.confirmed_findings)

    if verdict == "warning":
        desc = f"PR Sentinel: Review complete — {total_issues} issue(s) detected"
    else:
        desc = "PR Sentinel: All checks passed (clean)"

    return {
        "state": "success",
        "context": "pr-sentinel/review",
        "description": desc,
    }
