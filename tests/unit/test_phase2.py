from src.pr_sentinel.models.blackboard import CommentDraft, PRFile, PRMeta, SkippedFile
from src.pr_sentinel.models.state import PostedComment, PRState
from src.pr_sentinel.phase2.dedupe import reconcile_drafts_with_state
from src.pr_sentinel.phase2.renderer import render_comment_body, render_review_summary
from src.pr_sentinel.phase2.runner import run_phase2
from src.pr_sentinel.models.blackboard import BlackBoard


def test_reconcile_drafts_deduplication_and_resolution():
    state = PRState(pr_id=1)

    draft1 = CommentDraft(
        id="d1",
        fingerprint="fp_secret_1",
        path="src/config.py",
        line=10,
        category="secret",
        severity="blocker",
        basis="secret_verified",
        issue="AWS key leaked",
        evidence="AKIA****",
        verdict="keep",
    )

    # 1. First commit: draft1 is new
    new_drafts, resolved = reconcile_drafts_with_state([draft1], state)
    assert len(new_drafts) == 1
    assert len(resolved) == 0

    # Simulate posting it
    state.posted.append(
        PostedComment(
            fingerprint="fp_secret_1",
            path="src/config.py",
            line=10,
            category="secret",
            status="open",
        )
    )

    # 2. Second commit: same draft1 arrives (line number might move, but fp is same)
    new_drafts_c2, resolved_c2 = reconcile_drafts_with_state([draft1], state)
    assert len(new_drafts_c2) == 0  # Deduped! No spam.
    assert len(resolved_c2) == 0

    # 3. Third commit: developer fixed the key, no drafts emitted
    new_drafts_c3, resolved_c3 = reconcile_drafts_with_state([], state)
    assert len(new_drafts_c3) == 0
    assert len(resolved_c3) == 1
    assert resolved_c3[0].fingerprint == "fp_secret_1"  # Resolved!


def test_render_comment_and_summary():
    draft = CommentDraft(
        id="d2",
        fingerprint="fp_test_123",
        path="src/calc.py",
        line=5,
        category="missing_test",
        severity="warning",
        basis="search",
        issue="Untested function",
        evidence="No tests import calc",
        suggestion="Add unit test",
    )

    body = render_comment_body(draft)
    assert "⚠️ **WARNING**: Untested function" in body
    assert "<!-- prbot:fp=fp_test_123" in body

    # Summary with disclosure
    summary = render_review_summary("FINDINGS", 1, ["scripts/deploy.sh"])
    assert "Identified **1** new finding(s)" in summary
    assert "Automated checks were incomplete or skipped for: `scripts/deploy.sh`" in summary


def test_run_phase2_findings():
    meta = PRMeta(pr_id=1, base="main", head="feat", head_sha="111", author="dev")
    bb = BlackBoard(
        meta=meta,
        skipped=[SkippedFile(path="scripts/deploy.sh", reason="script")],
        comment_drafts=[
            CommentDraft(
                id="d1",
                fingerprint="fp_1",
                path="src/calc.py",
                line=2,
                category="not_tested",
                severity="warning",
                basis="ast",
                issue="calculate untested",
                evidence="ast check",
                verdict="keep",
            )
        ],
    )

    out = run_phase2(bb, is_phase1_completed=True)
    assert out.result == "FINDINGS"
    assert out.status_state == "success"  # ADR-022: Pure advisory never locks status
    assert "Review complete" in out.status_description
    assert len(out.inline_comments) == 1
    assert "deploy.sh" in out.review_summary
    assert len(out.state.posted) == 1
    assert out.state.posted[0].fingerprint == "fp_1"
    assert out.state.posted[0].severity == "warning"


def test_run_phase2_clean():
    meta = PRMeta(pr_id=2, base="main", head="feat", head_sha="222", author="dev")
    bb = BlackBoard(meta=meta)

    out = run_phase2(bb, is_phase1_completed=True)
    assert out.result == "CLEAN"
    assert out.status_state == "success"
    assert len(out.inline_comments) == 0
    assert "Clean Pull Request" in out.review_summary


def test_run_phase2_silent_when_incomplete():
    meta = PRMeta(pr_id=3, base="main", head="feat", head_sha="333", author="dev")
    bb = BlackBoard(meta=meta)

    # Phase 1 failed/timed out
    out = run_phase2(bb, is_phase1_completed=False)
    assert out.result == "SILENT"
    assert out.status_state == "error"
    assert len(out.inline_comments) == 0


def test_phase2_secret_history_leak_lifecycle():
    """
    Tests ADR-021 & ADR-022:
    - Commit 0: Secret committed -> Green status with critical badge advisory.
    - Commit 1: Secret removed from diff -> Advisory warning summary, Green status.
    - Commit 2: Further edits -> Silent, Green status (no duplicate warning).
    """
    meta = PRMeta(pr_id=10, base="main", head="feat", head_sha="c0", author="ana")
    
    # 1. Commit 0: Secret added to .env.production
    bb_c0 = BlackBoard(
        meta=meta,
        comment_drafts=[
            CommentDraft(
                id="f1",
                fingerprint="fp_gh_token",
                path=".env.production",
                line=3,
                category="secret",
                severity="blocker",
                basis="secret_verified",
                issue="Hardcoded github token",
                evidence="ghp_****",
                verdict="keep",
            )
        ],
    )
    out_c0 = run_phase2(bb_c0, is_phase1_completed=True)
    assert out_c0.result == "FINDINGS"
    assert out_c0.status_state == "success"  # ADR-022: Pure advisory
    assert "critical issue(s) posted" in out_c0.status_description
    assert len(out_c0.inline_comments) == 1
    assert out_c0.state.posted[0].status == "open"
    assert out_c0.state.posted[0].severity == "blocker"
    
    # 2. Commit 1: Secret deleted from .env.production (diff is now clean)
    bb_c1 = BlackBoard(
        meta=meta,
        files=[PRFile(path=".env.production", status="modified", blob_sha="c1", diff="-ghp_token")],
        comment_drafts=[],
    )
    out_c1 = run_phase2(bb_c1, is_phase1_completed=True, state=out_c0.state)
    assert out_c1.result == "FINDINGS"
    assert out_c1.status_state == "success"  # ADR-021: Non-blocking advisory
    assert "Passed with security advisory" in out_c1.status_description
    assert "Security Advisory" in out_c1.review_summary
    assert len(out_c1.inline_comments) == 0
    # Original secret comment is resolved
    assert out_c1.state.posted[0].status == "resolved"
    # History leak marker recorded
    assert any(p.fingerprint == "history_leak:fp_gh_token" for p in out_c1.state.posted)

    # 3. Commit 2: Added documentation, no secrets
    bb_c2 = BlackBoard(
        meta=meta,
        files=[PRFile(path="docs/readme.md", status="added", blob_sha="c2", diff="+docs")],
        comment_drafts=[],
    )
    out_c2 = run_phase2(bb_c2, is_phase1_completed=True, state=out_c1.state)
    assert out_c2.result == "SILENT"  # Anti-spam: no repeat comment
    assert out_c2.status_state == "success"

    assert out_c2.review_summary == ""
    assert len(out_c2.inline_comments) == 0

