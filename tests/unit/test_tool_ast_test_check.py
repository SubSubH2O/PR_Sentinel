from src.pr_sentinel.models.blackboard import (
    BlackBoard,
    CoveredFile,
    LogicFile,
    PRFile,
    PRMeta,
)
from src.pr_sentinel.phase1.tools.ast_test_check import ast_test_check


def _setup_bb_for_ast_test_check() -> BlackBoard:
    meta = PRMeta(pr_id=1, base="main", head="feat", head_sha="111", author="dev")
    return BlackBoard(
        meta=meta,
        files=[
            PRFile(
                path="src/calc.py",
                status="modified",
                blob_sha="aaa",
                diff="""@@ -0,0 +1,4 @@
+def multiply(a, b):
+    return a * b
+def divide(a, b):
+    return a / b
+""",
                language="python",
            ),
            PRFile(
                path="tests/test_calc.py",
                status="modified",
                blob_sha="bbb",
                diff="""@@ -0,0 +1,3 @@
+from src.calc import multiply
+def test_multiply():
+    assert multiply(2, 3) == 6
+""",
                language="python",
            ),
        ],
        logic_files=[
            LogicFile(
                path="src/calc.py",
                by="ast",
                language="python",
                supports=["ast_test_check"],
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
    )


def test_ast_test_check_detects_tested_and_untested_symbols():
    bb = _setup_bb_for_ast_test_check()

    res = ast_test_check(bb, "src/calc.py")
    assert res["status"] == "ok"
    assert len(bb.ast_test_checks) == 2  # multiply and divide

    multiply_check = next(c for c in bb.ast_test_checks if c.symbol == "multiply")
    assert multiply_check.called is True
    assert multiply_check.has_assertions is True

    divide_check = next(c for c in bb.ast_test_checks if c.symbol == "divide")
    assert divide_check.called is False

    # Draft generated for uncalled symbol 'divide'
    assert len(bb.comment_drafts) == 1
    assert bb.comment_drafts[0].category == "not_tested"
    assert "divide" in bb.comment_drafts[0].issue


def test_ast_test_check_requires_supports_flag():
    bb = _setup_bb_for_ast_test_check()
    bb.logic_files[0].supports = []  # Remove ast_test_check support

    res = ast_test_check(bb, "src/calc.py")
    assert res["status"] == "error"
    assert "does not support ast_test_check" in res["error"]
