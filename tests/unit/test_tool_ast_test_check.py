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


def test_ast_test_check_skips_virtual_roles():
    bb = _setup_bb_for_ast_test_check()
    bb.covered_files[0].test_files = ["role:script"]

    res = ast_test_check(bb, "src/calc.py")
    assert res["status"] == "ok"
    assert len(bb.ast_test_checks) == 1
    assert bb.ast_test_checks[0].skipped is True
    assert len(bb.comment_drafts) == 0


def test_ast_test_check_ignores_private_symbols():
    meta = PRMeta(pr_id=1, base="main", head="feat", head_sha="111", author="dev")
    bb = BlackBoard(
        meta=meta,
        files=[
            PRFile(
                path="src/util.py",
                status="modified",
                blob_sha="aaa",
                diff="""@@ -0,0 +1,6 @@
+def public_func():
+    return _internal_helper()
+def _internal_helper():
+    return 42
+""",
                language="python",
            ),
            PRFile(
                path="tests/test_util.py",
                status="modified",
                blob_sha="bbb",
                diff="""@@ -0,0 +1,3 @@
+from src.util import public_func
+def test_public():
+    assert public_func() == 42
+""",
                language="python",
            ),
        ],
        logic_files=[
            LogicFile(
                path="src/util.py",
                by="ast",
                language="python",
                supports=["ast_test_check"],
            )
        ],
        covered_files=[
            CoveredFile(
                logic_file="src/util.py",
                test_files=["tests/test_util.py"],
                mapped_by="import",
                verified_by_ast=True,
            )
        ],
    )

    res = ast_test_check(bb, "src/util.py")
    assert res["status"] == "ok"
    # Only public_func should be checked; _internal_helper ignored
    checked_symbols = [c.symbol for c in bb.ast_test_checks]
    assert "public_func" in checked_symbols
    assert "_internal_helper" not in checked_symbols
    assert len(bb.comment_drafts) == 0


def test_ast_test_check_unavailable_test_file_marks_skipped():
    meta = PRMeta(pr_id=2, base="main", head="feat", head_sha="222", author="dev")
    bb = BlackBoard(
        meta=meta,
        files=[
            PRFile(
                path="src/service.py",
                status="modified",
                blob_sha="aaa",
                diff="@@ -0,0 +1,2 @@\ndef serve():\n    pass\n",
                language="python",
            ),
        ],
        logic_files=[
            LogicFile(
                path="src/service.py",
                by="ast",
                language="python",
                supports=["ast_test_check"],
            )
        ],
        covered_files=[
            CoveredFile(
                logic_file="src/service.py",
                test_files=["tests/historical_test.py"],
                mapped_by="import",
                verified_by_ast=True,
            )
        ],
    )

    res = ast_test_check(bb, "src/service.py")
    assert res["status"] == "ok"
    assert len(bb.ast_test_checks) == 1
    assert bb.ast_test_checks[0].skipped is True
    # Zero spurious comment drafts emitted
    assert len(bb.comment_drafts) == 0

