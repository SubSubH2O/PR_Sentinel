from src.pr_sentinel.models.blackboard import (
    BlackBoard,
    PRFile,
    PRMeta,
    SecretCandidate,
)
from src.pr_sentinel.phase1.tools.secret_verify import (
    SecretVerifyResponse,
    run_secret_verify,
)


def _setup_bb_with_candidate() -> BlackBoard:
    meta = PRMeta(pr_id=10, base="main", head="feat", head_sha="abc", author="dev")
    bb = BlackBoard(
        meta=meta,
        files=[
            PRFile(
                path="src/config.py",
                status="modified",
                blob_sha="111",
                diff="""@@ -1,3 +1,4 @@
 import os
+AWS_KEY = "[REDACTED]"
 def get_key():
""",
            )
        ],
        secret_candidates=[
            SecretCandidate(
                id="s1",
                path="src/config.py",
                line=2,
                type="aws_key",
                masked="AKIA****",
            )
        ],
    )
    return bb


def test_secret_verify_empty_and_invalid_ids():
    bb = _setup_bb_with_candidate()

    # Empty IDs
    res = run_secret_verify(bb, [])
    assert res["status"] == "error"
    assert "No candidate IDs" in res["error"]

    # Non-existent ID
    res = run_secret_verify(bb, ["s999"])
    assert res["status"] == "error"
    assert "Unknown candidate ID(s)" in res["error"]


def test_secret_verify_real_secret():
    bb = _setup_bb_with_candidate()

    caller = lambda prompt: SecretVerifyResponse(is_real=True, reflection="Real AWS access key pattern")
    res = run_secret_verify(bb, ["s1"], llm_caller=caller)

    assert res["status"] == "ok"
    assert len(bb.secret_verdicts) == 1
    assert bb.secret_verdicts[0].id == "s1"
    assert bb.secret_verdicts[0].is_real is True

    # Draft created for real secret
    assert len(bb.comment_drafts) == 1
    assert bb.comment_drafts[0].id == "draft_secret_s1"
    assert bb.comment_drafts[0].category == "secret"
    assert bb.comment_drafts[0].severity == "blocker"


def test_secret_verify_dummy_secret():
    bb = _setup_bb_with_candidate()

    caller = lambda prompt: SecretVerifyResponse(is_real=False, reflection="Test dummy key in fixtures")
    res = run_secret_verify(bb, ["s1"], llm_caller=caller)

    assert res["status"] == "ok"
    assert len(bb.secret_verdicts) == 1
    assert bb.secret_verdicts[0].id == "s1"
    assert bb.secret_verdicts[0].is_real is False

    # No comment draft for false positive / dummy
    assert len(bb.comment_drafts) == 0


def test_secret_verify_llm_exception_falls_back_to_real():
    bb = _setup_bb_with_candidate()

    def failing_caller(prompt):
        raise RuntimeError("API connection timeout")

    res = run_secret_verify(bb, ["s1"], llm_caller=failing_caller)

    assert res["status"] == "ok"
    # Fallback to real
    assert bb.secret_verdicts[0].is_real is True
    assert "failed" in res["verdicts"][0]["reflection"]
    assert len(bb.comment_drafts) == 1


def test_secret_verify_test_file_treated_as_safe_dummy():
    meta = PRMeta(pr_id=11, base="main", head="feat", head_sha="def", author="dev")
    bb = BlackBoard(
        meta=meta,
        files=[
            PRFile(
                path="tests/fixtures/tokens.json",
                status="modified",
                blob_sha="222",
                diff="""@@ -1,3 +1,4 @@
+  "github_token": "ghp_1234567890abcdefghijklmnopqrstuvwxyz"
""",
            )
        ],
        secret_candidates=[
            SecretCandidate(
                id="s2",
                path="tests/fixtures/tokens.json",
                line=1,
                type="github_token",
                masked="ghp_****",
            )
        ],
    )

    # When no LLM caller is passed, fallback heuristic handles test files as safe dummy
    res = run_secret_verify(bb, ["s2"])
    assert res["status"] == "ok"
    assert bb.secret_verdicts[0].is_real is False
    assert len(bb.comment_drafts) == 0

