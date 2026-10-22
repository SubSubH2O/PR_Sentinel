import pytest
from pydantic import ValidationError

from src.pr_sentinel.models.blackboard import (
    BlackBoard,
    LogicFile,
    NonLogicFile,
    PRFile,
    PRMeta,
)


def test_valid_blackboard_creation():
    meta = PRMeta(
        pr_id=101,
        base="main",
        head="feat/billing",
        head_sha="a1b2c3d",
        author="alice",
    )
    bb = BlackBoard(meta=meta)

    assert bb.meta.pr_id == 101
    assert bb.files == []
    assert bb.skipped == []
    assert bb.non_logic_files == []
    assert bb.logic_files == []


def test_independent_list_instances():
    """Ensure two BlackBoard instances do not share mutable list defaults."""
    bb1 = BlackBoard(meta=PRMeta(pr_id=1, base="m", head="f", head_sha="1", author="a"))
    bb2 = BlackBoard(meta=PRMeta(pr_id=2, base="m", head="f", head_sha="2", author="b"))

    bb1.files.append(PRFile(path="main.py", status="added", blob_sha="sha1"))
    assert len(bb1.files) == 1
    assert len(bb2.files) == 0


def test_invalid_pr_file_status_rejected():
    with pytest.raises(ValidationError):
        PRFile(path="foo.py", status="deleted_forever", blob_sha="abc123")  # type: ignore


def test_removed_status_normalized_to_deleted():
    file = PRFile(path="old_util.py", status="removed", blob_sha="abc123")
    assert file.status == "deleted"


def test_invalid_classification_by_rejected():
    with pytest.raises(ValidationError):
        NonLogicFile(path="README.md", by="human_review")  # type: ignore

    with pytest.raises(ValidationError):
        LogicFile(path="calc.py", by="guessing")  # type: ignore