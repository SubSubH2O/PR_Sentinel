from src.pr_sentinel.models.blackboard import BlackBoard, NonLogicFile, PRFile, PRMeta
from src.pr_sentinel.phase1.tools.classifier import (
    ClassifierResponse,
    run_classifier,
)


def _setup_bb_with_ambiguous() -> BlackBoard:
    meta = PRMeta(pr_id=1, base="main", head="feat", head_sha="111", author="dev")
    return BlackBoard(
        meta=meta,
        files=[
            PRFile(path="scripts/deploy.sh", status="added", blob_sha="aaa", diff="+echo 'deploy'"),
            PRFile(path="docs/guide.rst", status="added", blob_sha="bbb", diff="+User guide"),
            PRFile(path="already_done.md", status="added", blob_sha="ccc", diff="+Done"),
        ],
        non_logic_files=[NonLogicFile(path="already_done.md", by="rule")],
    )


def test_classifier_input_validation():
    bb = _setup_bb_with_ambiguous()

    # Empty paths
    res = run_classifier(bb, [])
    assert res["status"] == "error"

    # Unknown path
    res = run_classifier(bb, ["unknown.txt"])
    assert res["status"] == "error"
    assert "Unknown file path" in res["error"]


def test_classifier_skips_already_classified():
    bb = _setup_bb_with_ambiguous()

    res = run_classifier(bb, ["already_done.md"])
    assert res["status"] == "ok"
    assert res["classifications"][0]["status"] == "skipped"


def test_classifier_assigns_logic():
    bb = _setup_bb_with_ambiguous()

    caller = lambda prompt: ClassifierResponse(category="logic", reflection="Bash deployment commands")
    res = run_classifier(bb, ["scripts/deploy.sh"], llm_caller=caller)

    assert res["status"] == "ok"
    assert len(bb.logic_files) == 1
    lf = bb.logic_files[0]
    assert lf.path == "scripts/deploy.sh"
    assert lf.by == "llm"
    assert lf.supports == []  # Basic tier constraint
    assert lf.reason == "Bash deployment commands"


def test_classifier_assigns_non_logic_and_skipped():
    bb = _setup_bb_with_ambiguous()

    caller = lambda prompt: ClassifierResponse(category="non_logic", reflection="Documentation")
    res = run_classifier(bb, ["docs/guide.rst"], llm_caller=caller)

    assert res["status"] == "ok"
    assert any(f.path == "docs/guide.rst" and f.by == "llm" for f in bb.non_logic_files)


def test_classifier_llm_exception_defaults_to_non_logic():
    bb = _setup_bb_with_ambiguous()

    def failing_caller(prompt):
        raise ValueError("Timeout")

    res = run_classifier(bb, ["scripts/deploy.sh"], llm_caller=failing_caller)

    assert res["status"] == "ok"
    assert any(f.path == "scripts/deploy.sh" for f in bb.non_logic_files)
