from unittest.mock import MagicMock, patch
import pytest

from src.pr_sentinel.llm.ollama import OllamaClient, normalize_tool_args
from src.pr_sentinel.models.review_plan import FileSignature


def test_normalize_tool_args():
    assert normalize_tool_args("run_secret_verify", {"candidate_ids": ["c1"]}) == {"ids": ["c1"]}
    assert normalize_tool_args("run_classifier", {"path": "src/app.py"}) == {"paths": ["src/app.py"]}
    assert normalize_tool_args("judge", {"draft_id": "d1"}) == {"draft_ids": ["d1"]}
    assert normalize_tool_args("finish", {}) == {}


def test_ollama_client_init():
    client = OllamaClient(base_url="http://custom:11434/v1", model="test-model", timeout=15.0)
    assert client.base_url == "http://custom:11434/v1"
    assert client.model == "test-model"
    assert client.timeout == 15.0


def test_ollama_client_tool_callers_mapping():
    client = OllamaClient()
    callers = client.get_tool_callers()
    expected_keys = {
        "run_secret_verify",
        "run_classifier",
        "judge",
        "runtime_check",
        "map_tests",
        "planner",
    }
    assert expected_keys.issubset(set(callers.keys()))


@patch("src.pr_sentinel.llm.ollama.httpx.post")
def test_ollama_strategic_planner_parsing(mock_post):
    mock_post.return_value.json.return_value = {
        "choices": [
            {
                "message": {
                    "content": '{"runtime_check_targets": ["src/core.py"], "exempt_files": [], "reasons": {"src/core.py": "logic risk"}}'
                }
            }
        ]
    }
    mock_post.return_value.raise_for_status = MagicMock()

    client = OllamaClient()
    planner = client.get_strategic_planner()
    sigs = [FileSignature(path="src/core.py", lines_added=50, change_type="logic")]

    plan = planner(sigs)
    assert plan.runtime_check_targets == ["src/core.py"]
    assert plan.planning_failed is False


@patch("src.pr_sentinel.llm.ollama.httpx.post")
def test_ollama_secret_verifier_response(mock_post):
    mock_post.return_value.json.return_value = {
        "choices": [
            {
                "message": {
                    "content": '{"is_real": true, "reflection": "High entropy production key detected"}'
                }
            }
        ]
    }
    mock_post.return_value.raise_for_status = MagicMock()

    client = OllamaClient()
    verifier = client.get_secret_verifier()
    resp = verifier("Test prompt with AKIA123...")
    assert resp.is_real is True
    assert "High entropy" in resp.reflection
