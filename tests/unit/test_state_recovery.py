import pytest
from src.pr_sentinel.server.state_recovery import parse_comment_marker, reconstruct_pr_state


def test_parse_comment_marker():
    # Legacy marker
    props = parse_comment_marker("Some review text\n<!-- prbot:fp=fp123 -->")
    assert props == {"fp": "fp123"}

    # Rich marker
    props = parse_comment_marker(
        "🚫 **BLOCKER**: Issue text\n<!-- prbot:fp=961ba0851487;cat=runtime_error;sev=blocker;status=open -->"
    )
    assert props == {
        "fp": "961ba0851487",
        "cat": "runtime_error",
        "sev": "blocker",
        "status": "open",
    }

    # No marker
    assert parse_comment_marker("Regular human comment without marker") is None


def test_reconstruct_empty_comments():
    state = reconstruct_pr_state(pr_id=14, github_comments=[])
    assert state.pr_id == 14
    assert len(state.posted) == 0


def test_reconstruct_ignores_unmarked_comments():
    comments = [
        {"id": 1, "body": "Looks good to me!", "path": "main.py", "line": 10},
        {"id": 2, "body": "Can you rename this variable?", "path": "calc.py", "line": 5},
    ]
    state = reconstruct_pr_state(pr_id=14, github_comments=comments)
    assert len(state.posted) == 0


def test_reconstruct_rich_markers():
    comments = [
        {
            "id": 101,
            "body": "🚫 **BLOCKER**: Missing await\n<!-- prbot:fp=abc123;cat=runtime_error;sev=blocker;status=open -->",
            "path": "src/api.js",
            "line": 42,
        },
        {
            "id": 102,
            "body": "⚠️ **WARNING**: Missing test\n<!-- prbot:fp=def456;cat=missing_test;sev=warning;status=resolved -->",
            "path": "src/utils.py",
            "original_line": 15,
        },
    ]
    state = reconstruct_pr_state(pr_id=14, github_comments=comments)
    assert len(state.posted) == 2

    c1 = state.posted[0]
    assert c1.comment_id == 101
    assert c1.fingerprint == "abc123"
    assert c1.path == "src/api.js"
    assert c1.line == 42
    assert c1.category == "runtime_error"
    assert c1.severity == "blocker"
    assert c1.status == "open"

    c2 = state.posted[1]
    assert c2.comment_id == 102
    assert c2.fingerprint == "def456"
    assert c2.path == "src/utils.py"
    assert c2.line == 15
    assert c2.category == "missing_test"
    assert c2.severity == "warning"
    assert c2.status == "resolved"


def test_reconstruct_legacy_marker_fallback():
    comments = [
        {
            "id": 201,
            "body": "Review comment\n<!-- prbot:fp=legacy_fp -->",
            "path": "src/index.ts",
            "line": 8,
        }
    ]
    state = reconstruct_pr_state(pr_id=14, github_comments=comments)
    assert len(state.posted) == 1
    c = state.posted[0]
    assert c.fingerprint == "legacy_fp"
    assert c.path == "src/index.ts"
    assert c.line == 8
    assert c.severity == "warning"
    assert c.status == "open"
