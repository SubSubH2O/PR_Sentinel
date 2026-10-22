from src.pr_sentinel.models.blackboard import PRMeta
from src.pr_sentinel.phase0.runner import run_phase0


def test_phase0_multi_file_pipeline():
    meta = PRMeta(
        pr_id=482,
        base="main",
        head="feat/refund",
        head_sha="abc123",
        author="dev-a",
    )

    raw_files = [
        # 1. Lockfile -> skipped
        {
            "path": "package-lock.json",
            "status": "modified",
            "blob_sha": "0c7b",
            "diff": "@@ -1,3 +1,3 @@\n-old\n+new",
        },
        # 2. Markdown doc -> non-logic (by rule)
        {
            "path": "README.md",
            "status": "modified",
            "blob_sha": "e5a9",
            "diff": "@@ -1,2 +1,3 @@\n # Project\n+Added docs",
        },
        # 3. TypeScript interface only -> non-logic (by AST)
        {
            "path": "src/types.ts",
            "status": "added",
            "blob_sha": "99aa",
            "diff": "@@ -0,0 +1,4 @@\n+export interface User {\n+  id: string;\n+  name: string;\n+}",
        },
        # 4. Python code with function logic & AWS key -> logic (by AST) & secret candidate
        {
            "path": "src/calc.py",
            "status": "modified",
            "blob_sha": "9f2a",
            "diff": """@@ -1,3 +1,6 @@
 import os
+AWS_KEY = "AKIA2GHIJKLMN4OPQRST"
+def calculate(val: int) -> int:
+    return val * 2
""",
        },
        # 5. Unsupported language script -> ambiguous (left for Phase 1)
        {
            "path": "scripts/deploy.sh",
            "status": "added",
            "blob_sha": "55bb",
            "diff": "@@ -0,0 +1,3 @@\n+echo 'Deploying'\n+exit 0",
        },
    ]

    bb, ambiguous = run_phase0(meta, raw_files)

    # Invariants verification
    assert bb.meta.pr_id == 482
    assert len(bb.files) == 5

    # 1. Secret detected and diff redacted
    assert len(bb.secret_candidates) == 1
    assert bb.secret_candidates[0].type == "aws_key"
    assert bb.secret_candidates[0].masked == "AKIA****"
    assert bb.secret_candidates[0].path == "src/calc.py"

    calc_file = next(f for f in bb.files if f.path == "src/calc.py")
    assert "[REDACTED]" in calc_file.diff
    assert "AKIAIOSFODNN7EXAMPLE" not in calc_file.diff

    # 2. Skipped bucket
    assert any(f.path == "package-lock.json" and f.reason == "lockfile" for f in bb.skipped)

    # 3. Non-logic bucket
    non_logic_paths = {f.path: f.by for f in bb.non_logic_files}
    assert non_logic_paths.get("README.md") == "rule"
    assert non_logic_paths.get("src/types.ts") == "ast"

    # 4. Logic bucket
    assert len(bb.logic_files) == 1
    logic_entry = bb.logic_files[0]
    assert logic_entry.path == "src/calc.py"
    assert logic_entry.by == "ast"
    assert logic_entry.language == "python"
    assert "ast_test_check" in logic_entry.supports

    # 5. Ambiguous bucket
    assert len(ambiguous) == 1
    assert ambiguous[0].path == "scripts/deploy.sh"


def test_phase0_isolated_inner_block_change_is_classified_as_logic():
    """
    Verifies that when a diff only touches inner statements inside a function/block
    without including the function signature in the added lines (+),
    Phase 0 AST still classifies the file as logic.
    """
    meta = PRMeta(pr_id=483, base="main", head="feat", head_sha="def456", author="dev-b")
    raw_files = [
        {
            "path": "src/checkout.ts",
            "status": "modified",
            "blob_sha": "a1b2",
            "diff": """@@ -20,6 +20,6 @@
     const isReady = checkStatus();
     if (isReady) {
-        g++;
+        calculateShipping(order);
     }
""",
        }
    ]
    bb, _ = run_phase0(meta, raw_files)
    assert len(bb.logic_files) == 1
    assert bb.logic_files[0].path == "src/checkout.ts"
    assert bb.logic_files[0].by == "ast"

