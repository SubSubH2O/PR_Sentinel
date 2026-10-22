from src.pr_sentinel.phase0.signature import extract_file_signature


def test_signature_python_extraction():
    diff = """@@ -1,3 +1,7 @@
 import os
+import sys
+from typing import Any
+def authenticate(user: str, token: str) -> bool:
+    return True
"""
    sig = extract_file_signature(
        path="src/auth.py",
        status="modified",
        diff=diff,
        change_type="logic",
        language="python",
        has_secret_candidate=False,
    )

    assert sig.path == "src/auth.py"
    assert sig.change_type == "logic"
    assert sig.lines_added == 4
    assert sig.lines_deleted == 0
    assert "import sys" in sig.imports_added
    assert "from typing import Any" in sig.imports_added
    assert "authenticate" in sig.changed_symbols
    assert sig.new_symbols == []
    assert sig.risk_hint == "Security/Auth sensitive module"
    assert sig.extraction_status == "complete"


def test_signature_new_file():
    diff = """@@ -0,0 +1,5 @@
+class TokenService:
+    def __init__(self):
+        pass
+"""
    sig = extract_file_signature(
        path="src/tokens.py",
        status="added",
        diff=diff,
        change_type="logic",
        language="python",
    )

    assert sig.new_symbols == ["TokenService"]
    assert sig.changed_symbols == []


def test_signature_unsupported_language_fallback():
    diff = "@@ -0,0 +1,4 @@\n+#/bin/bash\n+function deploy() {\n+  echo 'deploying'\n+}\n"
    sig = extract_file_signature(
        path="scripts/deploy.sh",
        status="added",
        diff=diff,
        change_type="config",
        language="unknown",
    )

    assert sig.lines_added == 4
    assert sig.extraction_status == "partial"
    assert "deploy" in sig.new_symbols
