from src.pr_sentinel.phase0.secrets import scan_and_redact


def test_detects_added_secret_with_accurate_line():
    diff = """@@ -1,4 +10,5 @@
 import os
+AWS_KEY = "AKIAIOSFODNN7EXAMPLE"
 def connect():
     pass
"""
    candidates, redacted, next_id = scan_and_redact(diff, "src/config.py", start_id=1)

    assert len(candidates) == 1
    c = candidates[0]
    assert c.id == "s1"
    assert c.path == "src/config.py"
    assert c.line == 11  # line 10 is 'import os', line 11 is the added key
    assert c.type == "aws_key"
    assert c.masked == "AKIA****"
    assert next_id == 2


def test_ignores_deleted_secret():
    diff = """@@ -1,5 +1,4 @@
 import os
-AWS_KEY = "AKIAIOSFODNN7EXAMPLE"
 def connect():
     pass
"""
    candidates, redacted, next_id = scan_and_redact(diff, "src/config.py", start_id=1)

    assert len(candidates) == 0
    assert next_id == 1
    assert "AKIAIOSFODNN7EXAMPLE" in redacted  # untouched because it was deleted code


def test_redacts_secret_in_diff():
    diff = """@@ -1,3 +1,4 @@
+KEY = "ghp_111122223333444455556666777788889999"
"""
    candidates, redacted, _ = scan_and_redact(diff, "src/auth.ts")

    assert len(candidates) == 1
    assert candidates[0].type == "github_token"
    assert "ghp_111122223333444455556666777788889999" not in redacted
    assert 'KEY = "[REDACTED]"' in redacted


def test_multi_hunk_accurate_line_counting():
    diff = """@@ -1,3 +5,4 @@
 import os
+AWS_KEY = "AKIAIOSFODNN7EXAMPLE"
 def foo():
@@ -20,3 +50,4 @@
 def bar():
+OPENAI_KEY = "sk-1234567890abcdef12345678"
"""
    candidates, _, _ = scan_and_redact(diff, "src/multi.py")

    assert len(candidates) == 2
    assert candidates[0].line == 6   # 5 + 1
    assert candidates[0].type == "aws_key"

    assert candidates[1].line == 51  # 50 + 1
    assert candidates[1].type == "openai_key"
