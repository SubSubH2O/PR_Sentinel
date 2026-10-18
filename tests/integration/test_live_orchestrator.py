import os
import httpx
import pytest

from src.pr_sentinel.llm.ollama import OllamaClient
from src.pr_sentinel.models.blackboard import PRMeta
from src.pr_sentinel.phase0.runner import run_phase0
from src.pr_sentinel.phase1.orchestrator import run_orchestrator


def _is_ollama_available() -> bool:
    try:
        resp = httpx.get("http://localhost:11434/api/tags", timeout=2.0)
        return resp.status_code == 200
    except Exception:
        return False


@pytest.mark.skipif(not _is_ollama_available(), reason="Local Ollama instance not reachable")
def test_live_ollama_orchestrator_loop():
    """
    Live integration test: Proves that a real LLM (qwen2.5-coder) autonomously
    interacts with the tools and guides the blackboard to Completion Gate approval.
    """
    meta = PRMeta(pr_id=777, base="main", head="feat/billing", head_sha="abc789", author="dev-c")

    raw_files = [
        # 1. Config with AWS key
        {
            "path": "src/config.py",
            "status": "modified",
            "blob_sha": "c1",
            "diff": """@@ -0,0 +1,3 @@
+AWS_KEY = "AKIAIOSFODNN7EXAMPLE"
+def get_region():
+    return "us-east-1"
+""",
        },
        # 2. Test file covering config.py
        {
            "path": "tests/test_config.py",
            "status": "added",
            "blob_sha": "c2",
            "diff": """@@ -0,0 +1,4 @@
+from src.config import get_region
+def test_region():
+    assert get_region() == "us-east-1"
+""",
        },
        # 3. Ambiguous setup script
        {
            "path": "scripts/init.sh",
            "status": "added",
            "blob_sha": "c3",
            "diff": "@@ -0,0 +1,2 @@\n+echo 'init'\n",
        },
    ]

    # Run Phase 0
    bb, _ = run_phase0(meta, raw_files)

    # Attach live Ollama client (both orchestrator dispatcher and semantic tool callers)
    client = OllamaClient(
        base_url=os.getenv("LLM_BASE_URL", "http://localhost:11434/v1"),
        model=os.getenv("LLM_MODEL", "qwen2.5-coder:7b-instruct-q3_K_M"),
        timeout=30.0,
    )

    # Run Orchestrator with both the real dispatcher and real sub-tool callers
    bb, is_completed = run_orchestrator(
        bb,
        dispatcher=client.get_dispatcher(),
        tool_callers=client.get_tool_callers(),
        max_steps=15,
    )

    # Verify that the live model drove the system to completion
    assert is_completed is True

    # Check that outcomes actually exist on the blackboard
    assert len(bb.secret_verdicts) == 1
    assert bb.secret_verdicts[0].id == "s1"

    # Ambiguous script classified
    assert any(f.path == "scripts/init.sh" for f in bb.non_logic_files)

    # Test mapping confirmed
    assert any(cf.logic_file == "src/config.py" for cf in bb.covered_files)
