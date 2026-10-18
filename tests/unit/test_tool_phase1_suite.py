from src.pr_sentinel.models.blackboard import (
    AstTestCheckResult,
    AsyncCheckResult,
    BlackBoard,
    CommentDraft,
    CoveredFile,
    LogicFile,
    PRFile,
    PRMeta,
    SecretCandidate,
    SecretVerdict,
)
from src.pr_sentinel.phase1.tools.finish import finish
from src.pr_sentinel.phase1.tools.inspect import get_blackboard_summary, get_diff
from src.pr_sentinel.phase1.tools.judge import JudgeResponse, judge
from src.pr_sentinel.phase1.tools.role_classify import (
    RoleClassifyResponse,
    role_classify,
)


def _setup_bb() -> BlackBoard:
    meta = PRMeta(pr_id=100, base="main", head="feat", head_sha="abc", author="dev")
    return BlackBoard(
        meta=meta,
        files=[
            PRFile(path="src/api.ts", status="modified", blob_sha="111", diff="@@ -1,2 +1,3 @@\n+fetch();"),
        ],
        logic_files=[LogicFile(path="src/api.ts", by="ast", language="typescript", supports=["ast_test_check", "async_check"])],
        covered_files=[CoveredFile(logic_file="src/api.ts", test_files=["tests/api.test.ts"], verified_by_ast=True)],
        ast_test_checks=[AstTestCheckResult(logic_file="src/api.ts", test_file="tests/api.test.ts", symbol="fetch", called=True, skipped=False, has_assertions=True, mocked=False)],
        async_checks=[AsyncCheckResult(path="src/api.ts", checked=True)],
    )


def test_finish_tool():
    bb = _setup_bb()
    # Satisfied gate
    res = finish(bb)
    assert res["status"] == "ok"
    assert res["complete"] is True

    # Unsatisfied gate (add unresolved secret)
    bb.secret_candidates.append(SecretCandidate(id="s1", path="src/api.ts", line=1, type="key", masked="***"))
    res = finish(bb)
    assert res["status"] == "rejected"
    assert res["complete"] is False
    assert len(res["missing"]) == 1


def test_judge_tool():
    bb = _setup_bb()
    bb.comment_drafts.append(
        CommentDraft(
            id="draft_1",
            fingerprint="fp1",
            path="src/api.ts",
            line=2,
            category="not_tested",
            severity="warning",
            basis="llm",
            issue="Branch untested",
            evidence="Edge case",
        )
    )

    caller = lambda prompt: JudgeResponse(verdict="keep", reflection="Actionable defect")
    res = judge(bb, ["draft_1"], llm_caller=caller)
    assert res["status"] == "ok"
    assert bb.comment_drafts[0].verdict == "keep"

    # Drop verdict
    caller_drop = lambda prompt: JudgeResponse(verdict="drop", reflection="False alarm")
    judge(bb, ["draft_1"], llm_caller=caller_drop)
    assert bb.comment_drafts[0].verdict == "drop"


def test_role_classify_tool():
    bb = _setup_bb()
    bb.comment_drafts.append(
        CommentDraft(
            id="draft_async_1",
            fingerprint="fp_async",
            path="src/api.ts",
            line=2,
            category="unhandled_async",
            severity="warning",
            basis="ast",
            issue="Floating promise",
            evidence="fetch() not awaited",
        )
    )

    caller_consumer = lambda prompt: RoleClassifyResponse(role="consumer", reflection="Express route handler")
    res = role_classify(bb, ["draft_async_1"], llm_caller=caller_consumer)
    assert res["status"] == "ok"
    assert bb.comment_drafts[0].verdict == "keep"

    caller_supplier = lambda prompt: RoleClassifyResponse(role="supplier", reflection="Internal util")
    role_classify(bb, ["draft_async_1"], llm_caller=caller_supplier)
    assert bb.comment_drafts[0].verdict == "drop"


def test_inspect_and_summary_tools():
    bb = _setup_bb()
    summary = get_blackboard_summary(bb)
    assert summary["status"] == "ok"
    assert summary["files_total"] == 1
    assert summary["unclassified_files"] == []
    assert summary["unresolved_secrets"] == []

    diff_res = get_diff(bb, "src/api.ts")
    assert diff_res["status"] == "ok"
    assert "fetch()" in diff_res["diff"]
