from src.pr_sentinel.models.blackboard import (
    BlackBoard,
    CommentDraft,
    LogicFile,
    PRFile,
    PRMeta,
)
from src.pr_sentinel.phase1.tools.runtime_check import RuntimeFinding, runtime_check


def _create_test_blackboard() -> BlackBoard:
    meta = PRMeta(pr_id=101, base="main", head="feat", head_sha="abc", author="dev")
    return BlackBoard(
        meta=meta,
        files=[
            PRFile(
                path="src/service.js",
                status="modified",
                blob_sha="111",
                diff="""@@ -1,2 +1,6 @@
 import api from './api';
+export async function load(id) {
+  const res = api.get(id);
+  return res.json();
+}
+const x = 1; x = 2;
""",
                language="javascript",
            )
        ],
        logic_files=[
            LogicFile(path="src/service.js", by="ast", language="javascript", supports=["runtime_check"])
        ],
    )


def test_runtime_check_records_result_and_creates_drafts():
    bb = _create_test_blackboard()

    mock_findings = [
        RuntimeFinding(
            line=5,
            rule="runtime/missing-await",
            message="Promise is not awaited before calling .json()",
            evidence="const res = api.get(id); return res.json();",
            confidence="medium_semantic",
        ),
        RuntimeFinding(
            line=7,
            rule="runtime/const-reassign",
            message="Assignment to constant variable",
            evidence="const x = 1; x = 2;",
            confidence="high_deterministic",
        ),
    ]

    mock_checker = lambda file_path, diff, language, existing_findings: mock_findings

    res = runtime_check(bb, "src/service.js", checker=mock_checker)

    assert res["status"] == "ok"
    assert res["checked"] is True
    assert res["findings_count"] == 2

    # Check blackboard recorded the check
    assert any(c.path == "src/service.js" and c.checked for c in bb.runtime_checks)

    # Check drafts were created with dual-track validation
    assert len(bb.comment_drafts) == 2

    missing_await_draft = next(d for d in bb.comment_drafts if d.rule == "runtime/missing-await")
    assert missing_await_draft.category == "runtime_error"
    assert missing_await_draft.basis == "llm"
    assert missing_await_draft.verdict is None  # Medium semantic -> routes to judge

    const_draft = next(d for d in bb.comment_drafts if d.rule == "runtime/const-reassign")
    assert const_draft.category == "runtime_error"
    assert const_draft.basis == "static"
    assert const_draft.verdict == "keep"  # High deterministic -> bypasses judge


def test_runtime_check_deduplication_injects_existing_findings():
    bb = _create_test_blackboard()

    # Pre-populate blackboard with an existing finding on line 7
    bb.comment_drafts.append(
        CommentDraft(
            id="draft_pre_existing",
            fingerprint="fp123",
            path="src/service.js",
            line=7,
            category="runtime_error",
            severity="warning",
            basis="static",
            issue="Pre-existing issue",
            evidence="line 7",
            rule="runtime/const-reassign",
            verdict="keep",
        )
    )

    received_existing = []

    def mock_checker(file_path, diff, language, existing_findings):
        nonlocal received_existing
        received_existing = existing_findings
        return []

    res = runtime_check(bb, "src/service.js", checker=mock_checker)
    assert res["status"] == "ok"
    assert len(received_existing) == 1
    assert received_existing[0]["line"] == 7
    assert received_existing[0]["rule"] == "runtime/const-reassign"


def test_runtime_check_rejects_unregistered_file():
    bb = _create_test_blackboard()
    res = runtime_check(bb, "src/nonexistent.py")
    assert res["status"] == "error"
    assert "not a registered logic file" in res["error"]
