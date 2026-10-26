from src.pr_sentinel.models.blackboard import (
    BlackBoard,
    PRMeta,
)
from src.pr_sentinel.phase0.runner import run_phase0
from src.pr_sentinel.phase1.runner import run_phase1


def _create_multi_file_pr_blackboard() -> BlackBoard:
    meta = PRMeta(pr_id=500, base="main", head="feat/auth", head_sha="def456", author="dev-b")
    raw_files = [
        # 1. Markdown doc -> non-logic (by rule)
        {
            "path": "README.md",
            "status": "modified",
            "blob_sha": "111",
            "diff": "@@ -1,2 +1,3 @@\n # Doc\n+Notes",
        },
        # 2. Python logic with AWS secret
        {
            "path": "src/auth.py",
            "status": "modified",
            "blob_sha": "222",
            "diff": """@@ -0,0 +1,5 @@
+AWS_KEY = "AKIA2GHIJKLMN4OPQRST"
+def login(username, password):
+    return True
+""",
        },
        # 3. Python test file
        {
            "path": "tests/test_auth.py",
            "status": "added",
            "blob_sha": "333",
            "diff": """@@ -0,0 +1,4 @@
+from src.auth import login
+def test_login():
+    assert login('user', 'pass') is True
+""",
        },
        # 4. Ambiguous script
        {
            "path": "scripts/setup.sh",
            "status": "added",
            "blob_sha": "444",
            "diff": "@@ -0,0 +1,2 @@\n+echo 'setup'\n",
        },
    ]

    bb, _ = run_phase0(meta, raw_files)
    return bb


def test_phase1_runner_runs_to_completion():
    bb = _create_multi_file_pr_blackboard()

    # Run Phase 1 runner with default deterministic policy
    bb, is_completed = run_phase1(bb)

    # Must complete cleanly
    assert is_completed is True

    # 1. Secret candidate was verified
    assert len(bb.secret_verdicts) == 1
    assert bb.secret_verdicts[0].id == "s1"
    assert bb.secret_verdicts[0].is_real is True

    # 2. Ambiguous file classified
    assert any(f.path == "scripts/setup.sh" for f in bb.non_logic_files)

    # 3. Test mapping verified by AST
    assert len(bb.covered_files) == 1
    assert bb.covered_files[0].logic_file == "src/auth.py"
    assert bb.covered_files[0].verified_by_ast is True

    # 4. AST test check ran
    assert len(bb.ast_test_checks) >= 1
    login_check = next(c for c in bb.ast_test_checks if c.symbol == "login")
    assert login_check.called is True
    assert login_check.has_assertions is True
