import logging
from typing import Any, Callable, Optional

from src.pr_sentinel.models.blackboard import BlackBoard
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
)

logger = logging.getLogger("pr_sentinel.orchestrator")

TOOL_DISPATCH_TABLE: dict[str, Callable[..., dict]] = {
    "run_secret_verify": run_secret_verify,
    "run_classifier": run_classifier,
    "map_tests": map_tests,
    "ast_test_check": ast_test_check,
    "async_check": async_check,
    "role_classify": role_classify,
    "judge": judge,
    "get_diff": get_diff,
    "finish": finish,
}


def default_policy_dispatcher(summary: dict) -> dict:
    """
    Deterministic rule-based policy used when no external LLM dispatcher is injected.
    Picks the next required action based on pending blackboard outcomes.
    """
    if summary["unresolved_secrets"]:
        return {"tool": "run_secret_verify", "args": {"ids": summary["unresolved_secrets"]}}

    if summary["unclassified_files"]:
        return {"tool": "run_classifier", "args": {"paths": summary["unclassified_files"]}}

    if summary["unmapped_logic_files"]:
        # Map first unmapped logic file
        return {"tool": "map_tests", "args": {"logic_path": summary["unmapped_logic_files"][0]}}

    if summary["pending_ast_test_checks"]:
        return {"tool": "ast_test_check", "args": {"logic_path": summary["pending_ast_test_checks"][0]}}

    if summary["pending_async_checks"]:
        return {"tool": "async_check", "args": {"logic_path": summary["pending_async_checks"][0]}}

    if summary["pending_judge_drafts"]:
        return {"tool": "judge", "args": {"draft_ids": summary["pending_judge_drafts"]}}

    # When everything pending is resolved, request completion
    return {"tool": "finish", "args": {}}


def run_orchestrator(
    bb: BlackBoard,
    dispatcher: Optional[Callable[[dict], dict]] = None,
    max_steps: Optional[int] = None,
) -> tuple[BlackBoard, bool]:
    """
    Executes the Phase 1 AI Orchestrator loop.
    Repeatedly prompts the dispatcher with compact blackboard summaries until
    the Completion Gate passes or safety fuses trip.
    
    Returns:
        (blackboard, is_completed)
    """
    step_cap = max_steps or max(20, 5 * len(bb.files))
    step = 0
    gate_rejections = 0
    dispatch_fn = dispatcher or default_policy_dispatcher

    logger.info("Starting Phase 1 Orchestrator loop (step_cap=%d)", step_cap)

    while step < step_cap:
        if gate_rejections >= 3:
            logger.warning("Safety fuse tripped: 3 gate rejections reached without resolution.")
            return (bb, False)

        summary = get_blackboard_summary(bb)
        action = dispatch_fn(summary)
        tool_name = action.get("tool", "")
        tool_args = action.get("args", {})

        tool_fn = TOOL_DISPATCH_TABLE.get(tool_name)
        if not tool_fn:
            logger.error("Unknown tool requested: '%s'", tool_name)
            step += 1
            continue

        # Execute tool
        try:
            if tool_name == "finish":
                res = tool_fn(bb)
                if res.get("complete") is True:
                    logger.info("Completion Gate passed successfully at step %d.", step + 1)
                    return (bb, True)
                else:
                    gate_rejections += 1
                    logger.info("Completion Gate rejected (%d/3): %s", gate_rejections, res.get("missing"))
            else:
                res = tool_fn(bb, **tool_args)
        except Exception as e:
            logger.exception("Error executing tool '%s': %s", tool_name, e)

        step += 1

    logger.warning("Safety fuse tripped: exceeded max steps (%d).", step_cap)
    return (bb, False)
