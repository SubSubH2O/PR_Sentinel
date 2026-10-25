from typing import Any
from src.pr_sentinel.models.blackboard import BlackBoard, PRMetadata
from src.pr_sentinel.layers.layer1_triage import compute_diff_hash, run_layer1_triage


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
    Layer 5: Delivery & Reporting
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


def reconcile_commit_update(
    previous_bb: BlackBoard | None,
    current_meta: PRMetadata,
    raw_files: list[dict[str, Any]],
) -> BlackBoard:
    """
    Multi-Commit Reconciliation & Diff-Hash Caching:
    1. If a file's diff hash matches previous commit, reuses cached review results (0 LLM calls).
    2. If a file is new or touched, runs Layer 1 triage and resets status to PENDING for fresh review.
    3. Preserves global findings (e.g. Git history leaks).
    """
    new_bb = BlackBoard(meta=current_meta)

    # 1. Inherit all cached files and global findings from previous run
    if previous_bb:
        new_bb.global_findings = list(previous_bb.global_findings)
        for path, cached_file in previous_bb.files.items():
            new_bb.files[path] = cached_file.model_copy(deep=True)

    files_to_triage: list[dict[str, Any]] = []

    for file_info in raw_files:
        path = file_info.get("filename") or file_info.get("path", "")
        patch = file_info.get("patch") or file_info.get("diff", "")
        current_diff_hash = compute_diff_hash(path, patch)

        # Check for cache hit from previous run
        if path in new_bb.files:
            cached_file = new_bb.files[path]
            if cached_file.diff_hash == current_diff_hash:
                continue

        files_to_triage.append(file_info)

    if files_to_triage:
        run_layer1_triage(new_bb, files_to_triage)

    return new_bb
