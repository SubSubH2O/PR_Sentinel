from src.pr_sentinel.models.blackboard import (
    BlackBoard,
    FileRecord,
    FindingRecord,
    PRMetadata,
)
from src.pr_sentinel.phase2.renderer import render_pr_summary, compute_commit_status, compute_verdict


def test_render_pr_summary_clean():
    """Verify clean summary rendering when zero issues exist."""
    bb = BlackBoard(meta=PRMetadata(pr_id=1, commit_sha="sha1"))
    bb.files["app.py"] = FileRecord(path="app.py", review_status="VERIFIED_CLEAN")
    bb.files["README.md"] = FileRecord(path="README.md", review_status="SKIPPED", skip_reason="documentation")

    summary = render_pr_summary(bb)

    assert "### ✅ PR Sentinel: All checks passed (Clean)" in summary
    assert "Inspected 2 file(s)" in summary
    assert "Zero leaked credentials" in summary

    assert compute_verdict(bb) == "clean"
    status = compute_commit_status(bb)
    assert status["state"] == "success"
    assert "All checks passed (clean)" in status["description"]


def test_render_pr_summary_with_blocker_and_warning():
    """Verify issues rendering with compact bullets and fix suggestions."""
    bb = BlackBoard(meta=PRMetadata(pr_id=2, commit_sha="sha2"))
    f_blocker = FindingRecord(
        id="f1",
        file="config.py",
        line=12,
        category="secret",
        severity="blocker",
        accusation="Exposed AWS key",
        actionable_fix="Revoke key and move to .env",
        final_status="CONFIRMED",
    )
    f_warning = FindingRecord(
        id="f2",
        file="auth.py",
        line=42,
        category="runtime_error",
        severity="warning",
        accusation="User could be None",
        actionable_fix="Add if not user: return check",
        final_status="CONFIRMED",
    )
    bb.files["config.py"] = FileRecord(path="config.py", review_status="HAS_FINDINGS", findings=[f_blocker])
    bb.files["auth.py"] = FileRecord(path="auth.py", review_status="HAS_FINDINGS", findings=[f_warning])

    summary = render_pr_summary(bb)

    assert "### ⚠️ PR Sentinel: 2 issue(s) detected" in summary
    assert "🔴 **[Blocker]** `config.py:12` — Exposed AWS key" in summary
    assert "*Fix*: Revoke key and move to .env" in summary
    assert "🟡 **[Warning]** `auth.py:42` — User could be None" in summary
    assert "*Fix*: Add if not user: return check" in summary

    assert compute_verdict(bb) == "warning"
    status = compute_commit_status(bb)
    assert status["state"] == "success"
    assert "2 issue(s) detected" in status["description"]


def test_render_pr_summary_with_global_history_leak():
    """Verify global advisory warnings for commit history leaks."""
    bb = BlackBoard(meta=PRMetadata(pr_id=3, commit_sha="sha3"))
    bb.global_findings.append(
        FindingRecord(
            id="gf_leak",
            file="GLOBAL",
            line=0,
            category="secret_history_leak",
            severity="warning",
            accusation="Secret deleted from diff but exposed in past Git commit",
            actionable_fix="Rotate the leaked credential out-of-band",
            final_status="CONFIRMED",
        )
    )

    summary = render_pr_summary(bb)

    assert "### ⚠️ PR Sentinel: 1 issue(s) detected" in summary
    assert "Git Commit History — Secret deleted from diff" in summary
    assert "*Fix*: Rotate the leaked credential out-of-band" in summary

    assert compute_verdict(bb) == "warning"
    status = compute_commit_status(bb)
    assert status["state"] == "success"
    assert "1 issue(s) detected" in status["description"]
