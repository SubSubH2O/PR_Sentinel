from src.pr_sentinel.models.blackboard import CommentDraft, PRMeta, SkippedFile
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
    assert "<!-- prbot:fp=fp_test_123 -->" in body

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
    assert out.status_state == "failure"
    assert len(out.inline_comments) == 1
    assert "deploy.sh" in out.review_summary
    assert len(out.state.posted) == 1
    assert out.state.posted[0].fingerprint == "fp_1"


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
