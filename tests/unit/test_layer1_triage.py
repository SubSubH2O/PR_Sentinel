from src.pr_sentinel.models.blackboard import BlackBoard, PRMetadata
from src.pr_sentinel.layers.layer1_triage import (
    should_skip_file,
    compute_diff_hash,
    redact_secrets_in_text,
    scan_secrets_with_gitleaks,
    run_layer1_triage,
)


def test_should_skip_file_classifications():
    """Verify that lockfiles, docs, assets, and build artifacts are skipped."""
    # Documentation
    assert should_skip_file("README.md") == (True, "documentation")
    assert should_skip_file("docs/architecture.rst") == (True, "documentation")
    assert should_skip_file("LICENSE") == (True, "documentation")

    # Lockfiles
    assert should_skip_file("package-lock.json") == (True, "lockfile")
    assert should_skip_file("poetry.lock") == (True, "lockfile")
    assert should_skip_file("Cargo.lock") == (True, "lockfile")

    # Assets
    assert should_skip_file("assets/logo.png") == (True, "asset")
    assert should_skip_file("icons/check.svg") == (True, "asset")

    # Test Files
    assert should_skip_file("tests/test_scheduler.py") == (True, "test_file")
    assert should_skip_file("src/helpers.test.js") == (True, "test_file")
    assert should_skip_file("pkg/sessions/ops_test.go") == (True, "test_file")

    # Build / Vendored
    assert should_skip_file("dist/bundle.min.js") == (True, "build_or_vendored")
    assert should_skip_file("node_modules/pkg/index.js") == (True, "build_or_vendored")

    # Executable Source Code (NOT SKIPPED)
    assert should_skip_file("src/auth.py") == (False, "")
    assert should_skip_file("backend/routes/user.ts") == (False, "")
    assert should_skip_file("main.go") == (False, "")


def test_compute_diff_hash_deterministic():
    """Verify that diff hash is deterministic and sensitive to changes."""
    h1 = compute_diff_hash("auth.py", "@@ -1 +1 @@\n+x = 1")
    h2 = compute_diff_hash("auth.py", "@@ -1 +1 @@\n+x = 1")
    h3 = compute_diff_hash("auth.py", "@@ -1 +1 @@\n+x = 2")

    assert h1 == h2
    assert h1 != h3


def test_redact_secrets_in_text():
    """Verify that secrets are replaced with [REDACTED] without breaking formatting."""
    raw = "apiKey = 'AKIA1234567890ABCDEF' and token = 'secret_token_123'"
    secrets = ["AKIA1234567890ABCDEF", "secret_token_123"]
    redacted = redact_secrets_in_text(raw, secrets)

    assert "AKIA1234567890ABCDEF" not in redacted
    assert "secret_token_123" not in redacted
    assert "[REDACTED]" in redacted


def test_run_layer1_triage_with_skipped_and_clean_files():
    """Verify that layer 1 populates blackboard, marks skipped files, and sets pending files."""
    bb = BlackBoard(meta=PRMetadata(pr_id=1, commit_sha="sha1"))
    raw_files = [
        {"filename": "README.md", "status": "modified", "patch": "+# New Header"},
        {"filename": "poetry.lock", "status": "modified", "patch": "+package-name = 1.0.0"},
        {"filename": "src/app.py", "status": "added", "patch": "+def run():\n+    return True\n"},
    ]

    result = run_layer1_triage(bb, raw_files)

    assert len(result.files) == 3
    assert result.files["README.md"].review_status == "SKIPPED"
    assert result.files["README.md"].skip_reason == "documentation"
    assert result.files["poetry.lock"].review_status == "SKIPPED"
    assert result.files["poetry.lock"].skip_reason == "lockfile"

    # Code file is marked PENDING for Reviewer
    assert result.files["src/app.py"].review_status == "PENDING"
    assert len(result.files["src/app.py"].findings) == 0
    assert len(result.pending_files) == 1


def test_run_layer1_triage_detects_secrets():
    """Verify that secrets are detected, confirmed, and diff is redacted."""
    # A standard AWS token format recognized by Gitleaks
    aws_secret = "AKIAIOSFODNN7EXAMPLE"
    secret_diff = f"""--- a/config.py
+++ b/config.py
@@ -1,2 +1,3 @@
+AWS_KEY = "{aws_secret}"
"""
    bb = BlackBoard(meta=PRMetadata(pr_id=2, commit_sha="sha2"))
    raw_files = [
        {"filename": "config.py", "status": "modified", "patch": secret_diff, "content": f'AWS_KEY = "{aws_secret}"'},
    ]

    result = run_layer1_triage(bb, raw_files)
    config_file = result.files["config.py"]

    # Gitleaks detected the secret
    assert len(config_file.findings) >= 1
    sec_finding = config_file.findings[0]
    assert sec_finding.category == "secret"
    assert sec_finding.actionable_fix is not None
    assert sec_finding.source_layer == "layer1_deterministic"
    assert sec_finding.final_status == "CONFIRMED"

    # Secret is redacted from in-memory diff and content
    assert aws_secret not in config_file.diff
    assert "[REDACTED]" in config_file.diff
    assert aws_secret not in config_file.full_content
    assert "[REDACTED]" in config_file.full_content
    assert config_file.review_status == "HAS_FINDINGS"


def test_uri_credentials_detection_and_allowlists():
    """Verify that entropy-backed URI credentials match while templates and stopwords are ignored."""
    # 1. Real redis connection URL with high entropy password
    res1 = scan_secrets_with_gitleaks('+export const REDIS_URL = "redis://:bGDVGxctVkS65Kro@cache.prod.internal:6379/0";')
    assert len(res1) == 1
    assert res1[0]["RuleID"] == "uri-credentials"

    # 2. Real clickhouse connection URL (unlisted scheme)
    res2 = scan_secrets_with_gitleaks('+const URL = "clickhouse://u:Zq8mK2xPw9@host.internal:8123";')
    assert len(res2) == 1
    assert res2[0]["RuleID"] == "uri-credentials"

    # 3. Placeholder template <your_password>
    res3 = scan_secrets_with_gitleaks('+const URL = "redis://u:<your_password>@host.internal";')
    assert len(res3) == 0

    # 4. Placeholder template ${PASS}
    res4 = scan_secrets_with_gitleaks('+const URL = "postgres://u:${PASS}@host.internal";')
    assert len(res4) == 0

    # 5. Low-entropy stopword password
    res5 = scan_secrets_with_gitleaks('+const URL = "mysql://admin:password@host.internal";')
    assert len(res5) == 0

