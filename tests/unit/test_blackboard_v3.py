import json
from src.pr_sentinel.models.blackboard import (
    BlackBoard,
    PRMetadata,
    FileRecord,
    FindingRecord,
    DefenseRecord,
    JudgeRecord,
)


def test_blackboard_initialization():
    """Verify that an empty Blackboard initializes with valid defaults."""
    meta = PRMetadata(pr_id=42, commit_sha="abc1234", base_branch="main", head_branch="feat/test")
    bb = BlackBoard(meta=meta)

    assert bb.meta.pr_id == 42
    assert bb.meta.commit_sha == "abc1234"
    assert bb.files == {}
    assert bb.global_findings == []
    assert len(bb.all_findings) == 0
    assert len(bb.confirmed_findings) == 0
    assert len(bb.pending_files) == 0


def test_finding_lifecycle_transitions():
    """Verify that a Finding transitions through NEEDS_DEFENSE -> DEFENDED -> JUDGED."""
    meta = PRMetadata(pr_id=1, commit_sha="sha1")
    bb = BlackBoard(meta=meta)

    # 1. Reviewer proposes finding
    finding = FindingRecord(
        id="f1",
        file="src/auth.py",
        line=42,
        category="runtime_error",
        accusation="User could be None",
    )
    assert finding.final_status == "NEEDS_DEFENSE"
    assert finding.defense is None
    assert finding.judge is None

    # Attach to file
    file_rec = FileRecord(path="src/auth.py", review_status="PENDING", findings=[finding])
    bb.files["src/auth.py"] = file_rec

    assert len(bb.all_findings) == 1
    assert len(bb.confirmed_findings) == 0
    assert len(bb.pending_files) == 1

    # 2. Defender responds
    finding.defense = DefenseRecord(
        rebuttal="Line 12 has an if guard",
        status="REFUTED",
        external_files_inspected=[],
    )
    assert finding.defense.status == "REFUTED"

    # 3. Judge evaluates (drops finding)
    finding.judge = JudgeRecord(
        verdict="DROP",
        reason="Guard on line 12 prevents null access",
        actionable_fix=None,
    )
    finding.final_status = "DROPPED"
    file_rec.review_status = "VERIFIED_CLEAN"

    assert len(bb.confirmed_findings) == 0
    assert len(bb.pending_files) == 0


def test_blackboard_json_serialization_roundtrip():
    """Verify that BlackBoard serializes to JSON and deserializes identically."""
    meta = PRMetadata(pr_id=10, commit_sha="sha10")
    bb = BlackBoard(meta=meta)

    finding = FindingRecord(
        id="f_secret_1",
        file="config.py",
        line=5,
        category="secret",
        source_layer="layer1_deterministic",
        accusation="AWS Access Key detected",
        final_status="CONFIRMED",
    )
    bb.files["config.py"] = FileRecord(
        path="config.py",
        review_status="HAS_FINDINGS",
        diff_hash="hash123",
        findings=[finding],
    )
    bb.global_findings.append(
        FindingRecord(
            id="gf_1",
            file="GLOBAL",
            line=0,
            category="secret_history_leak",
            accusation="Secret committed in past commit",
            final_status="CONFIRMED",
        )
    )

    # Serialize to JSON
    json_data = bb.model_dump_json(indent=2)
    assert isinstance(json_data, str)
    assert "f_secret_1" in json_data
    assert "gf_1" in json_data

    # Deserialize back to Pydantic
    restored = BlackBoard.model_validate_json(json_data)
    assert restored.meta.pr_id == 10
    assert len(restored.files) == 1
    assert len(restored.all_findings) == 2
    assert len(restored.confirmed_findings) == 2
    assert restored.files["config.py"].findings[0].category == "secret"


def test_blackboard_save_and_load_disk_checkpoint(tmp_path):
    """Verify that blackboard.save() writes atomically without full_content, and load() restores."""
    meta = PRMetadata(pr_id=99, commit_sha="sha99")
    bb = BlackBoard(meta=meta)
    bb.files["service.py"] = FileRecord(
        path="service.py",
        diff="@@ -1 +1 @@\n+x = 1",
        full_content="def secret_code():\n    x = 1\n    return x\n",
        review_status="PENDING",
    )

    checkpoint_file = str(tmp_path / "blackboard.json")
    bb.save(checkpoint_file)

    # Verify full_content was excluded from the JSON file
    with open(checkpoint_file, "r") as f:
        raw_text = f.read()
    assert "secret_code" not in raw_text  # full_content excluded
    assert "service.py" in raw_text

    # Verify restored state
    loaded = BlackBoard.load(checkpoint_file)
    assert loaded.meta.pr_id == 99
    assert "service.py" in loaded.files
    assert loaded.files["service.py"].review_status == "PENDING"
