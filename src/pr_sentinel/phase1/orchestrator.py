import logging
from typing import Any, Callable, Optional

from src.pr_sentinel.models.blackboard import BlackBoard
from src.pr_sentinel.phase1.registry import TOOL_REGISTRY
from src.pr_sentinel.phase1.tools import get_blackboard_summary

logger = logging.getLogger("pr_sentinel.orchestrator")


def default_policy_dispatcher(summary: dict[str, Any]) -> dict[str, Any]:
    """
    Deterministic rule-based policy used when no external LLM dispatcher is injected.
    Picks the next required action based on pending blackboard outcomes.
    """
    if summary["unresolved_secrets"]:
        return {"tool": "run_secret_verify", "args": {"ids": summary["unresolved_secrets"]}}

    if summary["unclassified_files"]:
        return {"tool": "run_classifier", "args": {"paths": summary["unclassified_files"]}}

    if summary["unmapped_logic_files"]:
        return {"tool": "map_tests", "args": {"logic_path": summary["unmapped_logic_files"][0]}}

    if summary["pending_ast_test_checks"]:
        return {"tool": "ast_test_check", "args": {"logic_path": summary["pending_ast_test_checks"][0]}}

    if summary["pending_async_checks"]:
        return {"tool": "async_check", "args": {"logic_path": summary["pending_async_checks"][0]}}

    if summary.get("pending_runtime_checks"):
        return {"tool": "runtime_check", "args": {"logic_path": summary["pending_runtime_checks"][0]}}

    if summary["pending_judge_drafts"]:
        return {"tool": "judge", "args": {"draft_ids": summary["pending_judge_drafts"]}}

    # When all required items are resolved, request completion
    return {"tool": "finish", "args": {}}


def run_orchestrator(
    bb: BlackBoard,
    dispatcher: Optional[Callable[[dict[str, Any]], dict[str, Any]]] = None,
    tool_callers: Optional[dict[str, Callable[..., Any]]] = None,
    max_steps: Optional[int] = None,
) -> tuple[BlackBoard, bool]:
    """
    Executes the Phase 1 AI Orchestrator loop.
    Provider-agnostic: relies on abstract dispatcher and injected tool_callers.
    
    Returns:
        (blackboard, is_completed)
    """
    step_cap = max_steps or max(20, 5 * len(bb.files))
    step = 0
    gate_rejections = 0
    dispatch_fn = dispatcher or default_policy_dispatcher
    callers = tool_callers or {}

    logger.info("Starting Phase 1 Orchestrator loop (step_cap=%d)", step_cap)
    print(f"--> [Phase 1] Starting Orchestrator loop (max_steps={step_cap})...", flush=True)

    while step < step_cap:
        if gate_rejections >= 3:
            logger.warning("Safety fuse tripped: 3 gate rejections reached without resolution.")
            print("  --> [Phase 1] Safety fuse tripped: 3 gate rejections.", flush=True)
            return (bb, False)

        summary = get_blackboard_summary(bb)
        action = dispatch_fn(summary)
        tool_name = action.get("tool", "")
        tool_args = action.get("args", {})

        tool_def = TOOL_REGISTRY.get(tool_name)
        if not tool_def:
            logger.error("Unknown tool requested: '%s'", tool_name)
            step += 1
            continue

        # Prepare arguments, injecting LLM caller if the tool definition requires it
        kwargs = dict(tool_args)
        if tool_def.requires_llm and tool_name in callers:
            kwargs["llm_caller"] = callers[tool_name]

        print(f"  --> [Step {step + 1}/{step_cap}] Calling {tool_name} {tool_args or ''}", flush=True)

        # Execute tool
        try:
            if tool_name == "finish":
                res = tool_def.fn(bb)
                if res.get("complete") is True:
                    logger.info("Completion Gate passed successfully at step %d.", step + 1)
                    print(f"  --> [Step {step + 1}] Gate passed! Phase 1 complete.", flush=True)
                    return (bb, True)
                else:
                    gate_rejections += 1
                    logger.info("Completion Gate rejected (%d/3): %s", gate_rejections, res.get("missing"))
                    print(f"  --> [Step {step + 1}] Gate rejected ({gate_rejections}/3): {res.get('missing')}", flush=True)
            else:
                res = tool_def.fn(bb, **kwargs)
        except Exception as e:
            logger.exception("Error executing tool '%s': %s", tool_name, e)
            print(f"  --> [Step {step + 1}] Error in {tool_name}: {e}", flush=True)

        step += 1

    logger.warning("Safety fuse tripped: exceeded max steps (%d).", step_cap)
    print(f"  --> [Phase 1] Safety fuse tripped: exceeded max steps ({step_cap}).", flush=True)
    return (bb, False)
