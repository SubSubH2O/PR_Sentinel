from src.pr_sentinel.phase1.protocols import ToolDefinition
from src.pr_sentinel.phase1.tools import (
    ast_test_check,
    async_check,
    finish,
    get_blackboard_summary,
    get_diff,
    judge,
    map_tests,
    role_classify,
    run_classifier,
    run_secret_verify,
    runtime_check,
)

TOOL_REGISTRY: dict[str, ToolDefinition] = {
    "finish": ToolDefinition(
        name="finish",
        fn=finish,
        requires_llm=False,
        description="Completion Gate tool to verify all Phase 1 outcomes",
    ),
    "map_tests": ToolDefinition(
        name="map_tests",
        fn=map_tests,
        requires_llm=True,
        description="Pairs logic files with test files via two-stage AST scan and semantic agent fallback",
    ),
    "ast_test_check": ToolDefinition(
        name="ast_test_check",
        fn=ast_test_check,
        requires_llm=False,
        description="Inspects AST of test files for called symbols and assertions",
    ),
    "async_check": ToolDefinition(
        name="async_check",
        fn=async_check,
        requires_llm=False,
        description="Checks TypeScript/JS for floating promises and unhandled async",
    ),
    "get_diff": ToolDefinition(
        name="get_diff",
        fn=get_diff,
        requires_llm=False,
        description="Retrieves redacted unified diff for a file",
    ),
    "get_blackboard_summary": ToolDefinition(
        name="get_blackboard_summary",
        fn=get_blackboard_summary,
        requires_llm=False,
        description="Retrieves compact blackboard status snapshot",
    ),
    "run_secret_verify": ToolDefinition(
        name="run_secret_verify",
        fn=run_secret_verify,
        requires_llm=True,
        description="Verifies secret candidates as real credentials vs dummy mocks",
    ),
    "run_classifier": ToolDefinition(
        name="run_classifier",
        fn=run_classifier,
        requires_llm=True,
        description="Classifies ambiguous files into logic, non_logic, or skipped",
    ),
    "role_classify": ToolDefinition(
        name="role_classify",
        fn=role_classify,
        requires_llm=True,
        description="Classifies async enclosing function as consumer vs supplier",
    ),
    "judge": ToolDefinition(
        name="judge",
        fn=judge,
        requires_llm=True,
        description="Evaluates LLM drafts with a binary keep or drop verdict",
    ),
    "runtime_check": ToolDefinition(
        name="runtime_check",
        fn=runtime_check,
        requires_llm=True,
        description="Inspects logic diff for runtime bugs using two-tier hybrid verification",
    ),
}

