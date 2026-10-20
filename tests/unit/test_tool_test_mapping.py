from src.pr_sentinel.models.blackboard import BlackBoard, LogicFile, PRFile, PRMeta
from src.pr_sentinel.phase1.tools.map_tests import map_tests


def _setup_bb_for_mapping() -> BlackBoard:
    meta = PRMeta(pr_id=42, base="main", head="feat", head_sha="abc", author="dev")
    return BlackBoard(
        meta=meta,
        files=[
            PRFile(
                path="src/calc.py",
                status="modified",
                blob_sha="111",
                diff="""@@ -1,2 +1,3 @@
+def add(a, b):
+    return a + b
""",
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
    )


def test_map_tests_input_validation():
    bb = _setup_bb_for_mapping()
    res = map_tests(bb, "unknown/file.py")
    assert res["status"] == "error"
    assert "not a registered logic file" in res["error"]


def test_map_tests_finds_test_in_pr_files():
    bb = _setup_bb_for_mapping()
    # Add test file to PR files
    bb.files.append(
        PRFile(
            path="tests/test_calc.py",
            status="added",
            blob_sha="222",
            diff="""@@ -0,0 +1,4 @@
+from src.calc import add
+def test_add():
+    assert add(1, 2) == 3
+""",
            language="python",
        )
    )

    res = map_tests(bb, "src/calc.py")
    assert res["status"] == "ok"
    assert res["state"] == "covered"
    assert len(bb.covered_files) == 1
    assert bb.covered_files[0].logic_file == "src/calc.py"
    assert bb.covered_files[0].test_files == ["tests/test_calc.py"]
    assert bb.covered_files[0].verified_by_ast is True
    assert len(bb.comment_drafts) == 0


def test_map_tests_finds_test_in_default_branch():
    bb = _setup_bb_for_mapping()

    def fake_repo_search(path: str):
        return [
            {
                "path": "tests/legacy_test_suite.py",
                "content": "import sys\nfrom src import calc\ndef test_suite(): pass",
            }
        ]

    res = map_tests(bb, "src/calc.py", repo_search_fn=fake_repo_search)
    assert res["status"] == "ok"
    assert res["state"] == "covered"
    assert bb.covered_files[0].test_files == ["tests/legacy_test_suite.py"]
    assert bb.covered_files[0].verified_by_ast is True


def test_map_tests_records_missing_test_when_not_found():
    bb = _setup_bb_for_mapping()
    # Brand-new added file generates missing_test draft
    bb.files[0].status = "added"

    res = map_tests(bb, "src/calc.py")
    assert res["status"] == "ok"
    assert res["state"] == "missing_test"

    assert len(bb.missing_tests) == 1
    mt = bb.missing_tests[0]
    assert mt.path == "src/calc.py"
    assert "pr_files" in mt.searched
    assert "default_branch_search" in mt.searched

    # Draft created for brand-new file
    assert len(bb.comment_drafts) == 1
    draft = bb.comment_drafts[0]
    assert draft.category == "missing_test"
    assert draft.path == "src/calc.py"
    assert draft.severity == "warning"


def test_map_tests_trusts_existing_repo_for_modified_file():
    bb = _setup_bb_for_mapping()
    # Modified file with internal logic edit (no new function) satisfies completion gate without draft (ADR-011)
    bb.files[0].status = "modified"
    bb.files[0].diff = """@@ -5,3 +5,3 @@
-    return a - b
+    return a + b
"""

    res = map_tests(bb, "src/calc.py")
    assert res["status"] == "ok"
    assert res["state"] == "missing_test"
    assert len(bb.missing_tests) == 1
    assert len(bb.comment_drafts) == 0


def test_map_tests_warns_when_modified_file_adds_new_public_symbol():
    bb = _setup_bb_for_mapping()
    # Modified file that adds a brand-new public function triggers missing_test draft
    bb.files[0].status = "modified"
    bb.files[0].diff = """@@ -1,2 +1,4 @@
+def multiply(a, b):
+    return a * b
"""

    res = map_tests(bb, "src/calc.py")
    assert res["status"] == "ok"
    assert res["state"] == "missing_test"
    assert len(bb.missing_tests) == 1
    assert len(bb.comment_drafts) == 1
    assert "multiply" in bb.comment_drafts[0].issue



def test_map_tests_rejects_unrelated_test_file():
    bb = _setup_bb_for_mapping()
    # Add unrelated test file in PR that does NOT import calc
    bb.files.append(
        PRFile(
            path="tests/test_unrelated.py",
            status="added",
            blob_sha="333",
            diff="""@@ -0,0 +1,3 @@
+def test_something_else():
+    assert True
+""",
            language="python",
        )
    )

    res = map_tests(bb, "src/calc.py")
    # Should not pair with test_unrelated.py
    assert res["state"] == "missing_test"
    assert len(bb.covered_files) == 0
    assert len(bb.missing_tests) == 1


def test_map_tests_stage2_agent_exempts_script():
    bb = _setup_bb_for_mapping()
    bb.files[0].path = "scripts/benchmark.py"
    bb.logic_files[0].path = "scripts/benchmark.py"

    def mock_agent_caller(file_path: str, diff: str, existing_tests: list[str]) -> dict:
        return {"category": "script", "reason": "CLI script with main runner"}

    res = map_tests(bb, "scripts/benchmark.py", llm_caller=mock_agent_caller)
    assert res["status"] == "ok"
    assert res["state"] == "covered"
    assert res["test_files"] == ["role:script"]
    assert len(bb.covered_files) == 1
    assert len(bb.missing_tests) == 0
    assert len(bb.comment_drafts) == 0


def test_map_tests_stage2_agent_integration_covered():
    bb = _setup_bb_for_mapping()
    bb.files[0].path = "src/glue.py"
    bb.logic_files[0].path = "src/glue.py"

    def mock_agent_caller(file_path: str, diff: str, existing_tests: list[str]) -> dict:
        return {"category": "integration_covered", "reason": "Tested via e2e pipeline test"}

    res = map_tests(bb, "src/glue.py", llm_caller=mock_agent_caller)
    assert res["status"] == "ok"
    assert res["state"] == "covered"
    assert res["test_files"] == ["role:integration_covered"]
    assert len(bb.covered_files) == 1
    assert len(bb.missing_tests) == 0
    assert len(bb.comment_drafts) == 0


def test_map_tests_ignores_src_files_with_test_in_name():
    bb = _setup_bb_for_mapping()
    # Add a source file in src/ that happens to contain "test" in its name
    bb.files.append(
        PRFile(
            path="src/tools/ast_test_check.py",
            status="added",
            blob_sha="333",
            diff="""@@ -0,0 +1,4 @@
+from src.calc import add
+def ast_test_check():
+    pass
+""",
            language="python",
        )
    )

    res = map_tests(bb, "src/calc.py", repo_search_fn=lambda _: [])
    # Should NOT pair with src/tools/ast_test_check.py as if it were a test file
    assert res["state"] == "missing_test"
    assert len(bb.covered_files) == 0
