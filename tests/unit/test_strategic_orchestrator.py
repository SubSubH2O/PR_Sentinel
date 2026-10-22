from unittest.mock import MagicMock
from src.pr_sentinel.models.blackboard import BlackBoard, PRMeta
from src.pr_sentinel.models.review_plan import FileSignature, ReviewPlan
from src.pr_sentinel.phase0.runner import run_phase0
from src.pr_sentinel.phase1.orchestrator import (
    default_policy_dispatcher,
    run_orchestrator,
    run_strategic_pipeline,
)


def test_default_policy_dispatcher():
    summary = {
        "unresolved_secrets": ["s1"],
        "unclassified_files": [],
        "unmapped_logic_files": [],
        "pending_ast_test_checks": [],
        "pending_async_checks": [],
        "pending_judge_drafts": [],
    }
    action = default_policy_dispatcher(summary)
    assert action["tool"] == "run_secret_verify"
    assert action["args"]["ids"] == ["s1"]


def test_run_strategic_pipeline_direct():
    bb = _create_test_blackboard()
    bb, is_completed = run_strategic_pipeline(bb)
    assert is_completed is True



def _create_test_blackboard() -> BlackBoard:
    meta = PRMeta(pr_id=600, base="main", head="feat/test", head_sha="aaa111", author="alice")
    raw_files = [
        {
            "path": "src/core.py",
            "status": "modified",
            "blob_sha": "111",
            "diff": "@@ -0,0 +1,5 @@\n+def process():\n+    return 42\n",
        },
        {
            "path": "src/auth.py",
            "status": "modified",
            "blob_sha": "222",
            "diff": "@@ -0,0 +1,5 @@\n+def login():\n+    return True\n",
        },
        {
            "path": "tests/test_all.py",
            "status": "added",
            "blob_sha": "333",
            "diff": "@@ -0,0 +1,5 @@\n+from src.core import process\n+from src.auth import login\n+def test_all():\n+    assert process() == 42\n+    assert login() is True\n",
        },
    ]
    bb, _ = run_phase0(meta, raw_files)
    return bb


def test_strategic_pipeline_with_planner():
    bb = _create_test_blackboard()

    # Planner intentionally only selects src/auth.py for deep runtime check
    mock_planner = MagicMock(return_value=ReviewPlan(
        runtime_check_targets=["src/auth.py"],
        exempt_files=["src/core.py"],
        reasons={"src/auth.py": "auth risk"},
    ))

    runtime_caller = MagicMock(return_value=[])
    tool_callers = {"runtime_check": runtime_caller}

    bb, is_completed = run_orchestrator(
        bb,
        planner=mock_planner,
        tool_callers=tool_callers,
    )

    assert is_completed is True
    assert mock_planner.called
    # runtime_check should only have been called for src/auth.py
    assert runtime_caller.call_count == 1


def test_strategic_pipeline_planner_fallback_on_error():
    bb = _create_test_blackboard()

    # Planner raises an unexpected exception
    failing_planner = MagicMock(side_effect=RuntimeError("Ollama JSON parse error"))

    bb, is_completed = run_orchestrator(
        bb,
        planner=failing_planner,
    )

    # Must gracefully fall back and complete without crashing
    assert is_completed is True
    assert failing_planner.called
    assert len(bb.runtime_checks) == 2
