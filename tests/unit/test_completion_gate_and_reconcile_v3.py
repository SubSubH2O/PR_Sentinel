from src.pr_sentinel.models.blackboard import (
    BlackBoard,
    FileRecord,
    FindingRecord,
    DefenseRecord,
    JudgeRecord,
    PRMetadata,
)
from src.pr_sentinel.gate.completion_gate import evaluate_completion_gate
from src.pr_sentinel.layers.layer5_delivery import reconcile_commit_update


def test_completion_gate_passes_when_all_invariants_hold():
    """Verify gate passes when all files are completed and all findings terminal."""
    bb = BlackBoard(meta=PRMetadata(pr_id=1, commit_sha="sha1"))
    finding = FindingRecord(
        id="f1",
        file="auth.py",
        line=10,
        category="runtime_error",
        severity="blocker",
        source_layer="layer2_reviewer",
        accusation="None access",
        defense=DefenseRecord(rebuttal="Defended", status="REFUTED"),
        judge=JudgeRecord(verdict="KEEP", reason="Defect holds", actionable_fix="Add check"),
        actionable_fix="Add check",
        final_status="CONFIRMED",
    )
    bb.files["auth.py"] = FileRecord(
        path="auth.py",
        review_status="HAS_FINDINGS",
        findings=[finding],
    )
    bb.files["README.md"] = FileRecord(
        path="README.md",
        review_status="SKIPPED",
        skip_reason="documentation",
    )

    is_passed, violations = evaluate_completion_gate(bb)
    assert is_passed is True
    assert violations == []


def test_completion_gate_rejects_pending_files():
    """Verify gate fails if any file is still PENDING."""
    bb = BlackBoard(meta=PRMetadata(pr_id=2, commit_sha="sha2"))
    bb.files["app.py"] = FileRecord(path="app.py", review_status="PENDING")

    is_passed, violations = evaluate_completion_gate(bb)
    assert is_passed is False
    assert any("still PENDING" in v for v in violations)


def test_completion_gate_rejects_dangling_needs_defense_finding():
    """Verify gate fails if any finding was left unaddressed in NEEDS_DEFENSE."""
    bb = BlackBoard(meta=PRMetadata(pr_id=3, commit_sha="sha3"))
    finding = FindingRecord(
        id="f_dangle",
        file="api.py",
        line=5,
        category="concurrency",
        accusation="Unawaited call",
        final_status="NEEDS_DEFENSE",
    )
    bb.files["api.py"] = FileRecord(path="api.py", review_status="VERIFIED_CLEAN", findings=[finding])

    is_passed, violations = evaluate_completion_gate(bb)
    assert is_passed is False
    assert any("still in NEEDS_DEFENSE" in v for v in violations)


def test_completion_gate_rejects_unadjudicated_refuted_finding():
    """Verify gate fails if Defender refuted but Judge verdict is missing."""
    bb = BlackBoard(meta=PRMetadata(pr_id=4, commit_sha="sha4"))
    finding = FindingRecord(
        id="f_no_judge",
        file="worker.py",
        line=15,
        category="runtime_error",
        accusation="Missing key",
        defense=DefenseRecord(rebuttal="Key is preset", status="REFUTED"),
        judge=None,  # Missing Judge!
        final_status="CONFIRMED",
    )
    bb.files["worker.py"] = FileRecord(path="worker.py", review_status="HAS_FINDINGS", findings=[finding])

    is_passed, violations = evaluate_completion_gate(bb)
    assert is_passed is False
    assert any("lacks Judge verdict" in v for v in violations)


def test_reconciliation_caches_unchanged_files_and_resets_touched_files():
    """Verify that Commit 2 reuses unchanged files and resets touched files to PENDING."""
    # Commit 1
    meta1 = PRMetadata(pr_id=10, commit_sha="sha_c1")
    raw_files_c1 = [
        {"filename": "unchanged.py", "status": "modified", "patch": "@@ -1 +1 @@\n+a = 1"},
        {"filename": "will_change.py", "status": "modified", "patch": "@@ -1 +1 @@\n+b = 2"},
    ]
    bb_c1 = reconcile_commit_update(previous_bb=None, current_meta=meta1, raw_files=raw_files_c1)

    # Simulate that unchanged.py was completed
    bb_c1.files["unchanged.py"].review_status = "VERIFIED_CLEAN"
    assert bb_c1.files["unchanged.py"].review_status == "VERIFIED_CLEAN"

    # Commit 2: unchanged.py has same patch; will_change.py has new patch
    meta2 = PRMetadata(pr_id=10, commit_sha="sha_c2")
    raw_files_c2 = [
        {"filename": "unchanged.py", "status": "modified", "patch": "@@ -1 +1 @@\n+a = 1"},  # Same hash
        {"filename": "will_change.py", "status": "modified", "patch": "@@ -1 +1 @@\n+b = 999"},  # Changed hash
        {"filename": "brand_new.py", "status": "added", "patch": "@@ -1 +1 @@\n+c = 3"},  # New file
    ]

    bb_c2 = reconcile_commit_update(previous_bb=bb_c1, current_meta=meta2, raw_files=raw_files_c2)

    assert len(bb_c2.files) == 3

    # unchanged.py reused cached status from Commit 1
    assert bb_c2.files["unchanged.py"].review_status == "VERIFIED_CLEAN"

    # will_change.py was touched -> reset to PENDING for fresh review
    assert bb_c2.files["will_change.py"].review_status == "PENDING"

    # brand_new.py is newly added -> set to PENDING
    assert bb_c2.files["brand_new.py"].review_status == "PENDING"
