from src.pr_sentinel.models.blackboard import (
    BlackBoard,
    FileRecord,
    FindingRecord,
    PRMetadata,
)
from src.pr_sentinel.layers.layer5_delivery import (
    render_pr_summary,
    compute_commit_status,
    compute_verdict,
)


def test_render_pr_summary_clean_is_single_line():
    """Verify clean summary outputs strictly one clean line."""
    bb = BlackBoard(meta=PRMetadata(pr_id=1, commit_sha="sha1"))
    bb.files["app.py"] = FileRecord(path="app.py", review_status="VERIFIED_CLEAN")
    bb.files["README.md"] = FileRecord(path="README.md", review_status="SKIPPED", skip_reason="documentation")

    summary = render_pr_summary(bb)
    assert summary == "### ✅ PR Sentinel: All checks passed (Clean)"

    assert compute_verdict(bb) == "clean"
    status = compute_commit_status(bb)
    assert status["state"] == "success"
    assert "All checks passed (clean)" in status["description"]


def test_render_pr_summary_with_findings_lists_points_cleanly():
    """Verify issues rendering outputs minimal point form with fix suggestions."""
    bb = BlackBoard(meta=PRMetadata(pr_id=2, commit_sha="sha2"))
    f_secret = FindingRecord(
        id="f1",
        file="config.py",
        line=12,
        category="secret",
        severity="blocker",
        accusation="Exposed AWS key",
        actionable_fix="Revoke key and move to .env",
        final_status="CONFIRMED",
    )
    f_code = FindingRecord(
        id="f2",
        file="auth.py",
        line=42,
        category="runtime_error",
        severity="warning",
        accusation="User could be None",
        actionable_fix="Add if not user: return check",
        final_status="CONFIRMED",
    )
    bb.files["config.py"] = FileRecord(path="config.py", review_status="HAS_FINDINGS", findings=[f_secret])
    bb.files["auth.py"] = FileRecord(path="auth.py", review_status="HAS_FINDINGS", findings=[f_code])

    summary = render_pr_summary(bb)

    assert "### ⚠️ PR Sentinel: Issues detected" in summary
    assert "* `config.py:12` — Exposed AWS key" in summary
    assert "*Fix*: Revoke key and move to .env" in summary
    assert "* `auth.py:42` — User could be None" in summary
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

    assert "### ⚠️ PR Sentinel: Issues detected" in summary
    assert "* Git Commit History — Secret deleted from diff but exposed in past Git commit" in summary
    assert "*Fix*: Rotate the leaked credential out-of-band" in summary

    assert compute_verdict(bb) == "warning"
    status = compute_commit_status(bb)
    assert status["state"] == "success"
    assert "1 issue(s) detected" in status["description"]
