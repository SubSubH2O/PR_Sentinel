from src.pr_sentinel.models.blackboard import (
    AstTestCheckResult,
    AsyncCheckResult,
    BlackBoard,
    CommentDraft,
    CoveredFile,
    LogicFile,
    MissingTest,
    NonLogicFile,
    PRFile,
    PRMeta,
    SecretCandidate,
    SecretVerdict,
    SkippedFile,
)
from src.pr_sentinel.phase1.gate import evaluate_completion_gate


def _create_minimal_valid_blackboard() -> BlackBoard:
    meta = PRMeta(pr_id=1, base="main", head="feat", head_sha="123", author="dev")
    return BlackBoard(
        meta=meta,
        files=[
            PRFile(path="README.md", status="modified", blob_sha="1"),
            PRFile(path="src/calc.py", status="modified", blob_sha="2", language="python"),
        ],
        non_logic_files=[NonLogicFile(path="README.md", by="rule")],
        logic_files=[
            LogicFile(
                path="src/calc.py",
                by="ast",
                language="python",
                supports=["ast_test_check", "async_check"],
            )
        ],
        covered_files=[
            CoveredFile(
                logic_file="src/calc.py",
                test_files=["tests/test_calc.py"],
                mapped_by="import",
                verified_by_ast=True,
            )
        ],
        ast_test_checks=[
            AstTestCheckResult(
                logic_file="src/calc.py",
                test_file="tests/test_calc.py",
                symbol="calculate",
                called=True,
                skipped=False,
                has_assertions=True,
                mocked=False,
            )
        ],
        async_checks=[AsyncCheckResult(path="src/calc.py", checked=True)],
    )


def test_gate_passes_on_complete_blackboard():
    bb = _create_minimal_valid_blackboard()
    complete, missing = evaluate_completion_gate(bb)
    assert complete is True
    assert missing == []


def test_gate_rejects_missing_secret_verdict():
    bb = _create_minimal_valid_blackboard()
    bb.secret_candidates.append(
        SecretCandidate(id="s1", path="src/calc.py", line=10, type="aws_key", masked="AKIA****")
    )
    complete, missing = evaluate_completion_gate(bb)
    assert complete is False
    assert any("Secret candidate 's1'" in m for m in missing)

    # Adding the verdict satisfies the gate
    bb.secret_verdicts.append(SecretVerdict(id="s1", is_real=True))
    complete, missing = evaluate_completion_gate(bb)
    assert complete is True


def test_gate_rejects_unclassified_file():
    bb = _create_minimal_valid_blackboard()
    bb.files.append(PRFile(path="deploy.sh", status="added", blob_sha="3"))
    complete, missing = evaluate_completion_gate(bb)
    assert complete is False
    assert any("deploy.sh' is unclassified" in m for m in missing)

    # Put it in skipped
    bb.skipped.append(SkippedFile(path="deploy.sh", reason="script"))
    complete, missing = evaluate_completion_gate(bb)
    assert complete is True


def test_gate_rejects_unmapped_logic_file():
    bb = _create_minimal_valid_blackboard()
    bb.covered_files.clear()
    complete, missing = evaluate_completion_gate(bb)
    assert complete is False
    assert any("has no test mapping" in m for m in missing)


def test_gate_rejects_unverified_covered_file():
    bb = _create_minimal_valid_blackboard()
    bb.covered_files[0].verified_by_ast = False
    complete, missing = evaluate_completion_gate(bb)
    assert complete is False
    assert any("requires AST verification" in m for m in missing)


def test_gate_missing_test_search_audit():
    bb = _create_minimal_valid_blackboard()
    bb.covered_files.clear()
    # Missing search in default_branch
    bb.missing_tests.append(MissingTest(path="src/calc.py", searched=["pr_files"]))
    complete, missing = evaluate_completion_gate(bb)
    assert complete is False
    assert any("must search both pr_files and default branch" in m for m in missing)

    # Add default branch search source
    bb.missing_tests[0].searched.append("default_branch_import")
    complete, missing = evaluate_completion_gate(bb)
    assert complete is True


def test_gate_rejects_missing_ast_test_check():
    bb = _create_minimal_valid_blackboard()
    bb.ast_test_checks.clear()
    complete, missing = evaluate_completion_gate(bb)
    assert complete is False
    assert any("missing required 'ast_test_check'" in m for m in missing)


def test_gate_rejects_missing_async_check():
    bb = _create_minimal_valid_blackboard()
    bb.async_checks.clear()
    complete, missing = evaluate_completion_gate(bb)
    assert complete is False
    assert any("missing required 'async_check'" in m for m in missing)


def test_gate_rejects_unjudged_llm_draft():
    bb = _create_minimal_valid_blackboard()
    bb.comment_drafts.append(
        CommentDraft(
            id="d1",
            fingerprint="fp1",
            path="src/calc.py",
            line=5,
            category="not_tested",
            severity="warning",
            basis="llm",
            issue="Branch untested",
            evidence="Edge case not covered",
            verdict=None,  # No judge verdict yet
        )
    )
    complete, missing = evaluate_completion_gate(bb)
    assert complete is False
    assert any("LLM draft 'd1' has no judge verdict" in m for m in missing)

    bb.comment_drafts[0].verdict = "keep"
    complete, missing = evaluate_completion_gate(bb)
    assert complete is True
