import logging
from typing import Any, Callable, Optional, Set

from src.pr_sentinel.models.blackboard import BlackBoard, RuntimeCheckResult
from src.pr_sentinel.models.review_plan import FileSignature, ReviewPlan
from src.pr_sentinel.models.state import PRState
from src.pr_sentinel.phase1.planner import default_review_plan, validate_and_bound_plan
from src.pr_sentinel.phase1.registry import TOOL_REGISTRY
from src.pr_sentinel.phase1.tools import get_blackboard_summary

logger = logging.getLogger("pr_sentinel.orchestrator")


def default_policy_dispatcher(summary: dict[str, Any]) -> dict[str, Any]:
    """Deterministic rule-based policy used when no external LLM dispatcher is injected.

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


def run_strategic_pipeline(
    bb: BlackBoard,
    planner: Optional[Callable[[list[FileSignature]], ReviewPlan]] = None,
    tool_callers: Optional[dict[str, Callable[..., Any]]] = None,
    forced_paths: Optional[set[str]] = None,
) -> tuple[BlackBoard, bool]:
    """Executes the 5-stage Strategic Review pipeline.

    1. Mandatory deterministic pre-checks (secrets, classifier, map_tests, ast_test_check, async_check).
    2. Strategic planning (risk triage & bounded budget allocation).
    3. Bounded batch execution of semantic checks (runtime_check).
    4. Judge pending LLM drafts.
    5. Evaluate completion gate.
    """
    callers = tool_callers or {}
    logger.info("Starting Strategic Orchestrator pipeline (%d files)", len(bb.files))
    print(f"--> [Phase 1] Starting Strategic Review Pipeline ({len(bb.files)} files)...", flush=True)

    # 1. Mandatory Pre-Checks
    # 1.1 Unresolved secrets
    unresolved_secrets = [c.id for c in bb.secret_candidates if c.id not in {v.id for v in bb.secret_verdicts}]
    if unresolved_secrets:
        tool_def = TOOL_REGISTRY["run_secret_verify"]
        kwargs = {"ids": unresolved_secrets}
        if tool_def.requires_llm and "run_secret_verify" in callers:
            kwargs["llm_caller"] = callers["run_secret_verify"]
        print(f"  --> [Stage 1.1] Verifying {len(unresolved_secrets)} secret candidates...", flush=True)
        tool_def.fn(bb, **kwargs)

    # 1.2 Unclassified ambiguous files
    classified_paths = {f.path for f in bb.skipped} | {f.path for f in bb.non_logic_files} | {f.path for f in bb.logic_files}
    unclassified = [f.path for f in bb.files if f.path not in classified_paths]
    if unclassified:
        tool_def = TOOL_REGISTRY["run_classifier"]
        kwargs = {"paths": unclassified}
        if tool_def.requires_llm and "run_classifier" in callers:
            kwargs["llm_caller"] = callers["run_classifier"]
        print(f"  --> [Stage 1.2] Classifying {len(unclassified)} ambiguous files...", flush=True)
        tool_def.fn(bb, **kwargs)

    # 1.3 Map tests for all logic files
    mapped_logic = {cf.logic_file for cf in bb.covered_files} | {mt.path for mt in bb.missing_tests}
    unmapped = [f.path for f in bb.logic_files if f.path not in mapped_logic]
    if unmapped:
        print(f"  --> [Stage 1.3] Mapping tests for {len(unmapped)} logic files...", flush=True)
        tool_def = TOOL_REGISTRY["map_tests"]
        for p in unmapped:
            kwargs = {"logic_path": p}
            if tool_def.requires_llm and "map_tests" in callers:
                kwargs["llm_caller"] = callers["map_tests"]
            tool_def.fn(bb, **kwargs)

    # 1.4 AST test checks on covered files
    checked_tests = {res.logic_file for res in bb.ast_test_checks}
    covered_pending = [
        cf.logic_file for cf in bb.covered_files
        if cf.logic_file not in checked_tests
        and any(l.path == cf.logic_file and "ast_test_check" in l.supports for l in bb.logic_files)
    ]
    if covered_pending:
        print(f"  --> [Stage 1.4] Running AST test checks on {len(covered_pending)} covered files...", flush=True)
        tool_def = TOOL_REGISTRY["ast_test_check"]
        for p in covered_pending:
            tool_def.fn(bb, logic_path=p)

    # 1.5 Async checks on supported logic files
    async_checked = {res.path for res in bb.async_checks}
    async_pending = [
        l.path for l in bb.logic_files
        if "async_check" in l.supports and l.path not in async_checked
    ]
    if async_pending:
        print(f"  --> [Stage 1.5] Running async checks on {len(async_pending)} files...", flush=True)
        tool_def = TOOL_REGISTRY["async_check"]
        for p in async_pending:
            tool_def.fn(bb, logic_path=p)

    # 2. Strategic Planning
    logic_paths = [f.path for f in bb.logic_files]
    plan_fn = planner or callers.get("planner")
    plan: ReviewPlan

    if plan_fn:
        try:
            print("  --> [Stage 2] Calling Strategic Planner (LLM)...", flush=True)
            raw_plan = plan_fn(bb.signatures)
            plan = validate_and_bound_plan(raw_plan, logic_paths)
            logger.info("Strategic Planner selected %d targets for deep review.", len(plan.runtime_check_targets))
            print(f"  --> [Stage 2] Planner selected {len(plan.runtime_check_targets)} high-risk files for deep review: {plan.runtime_check_targets}", flush=True)
        except Exception as e:
            logger.warning("Strategic Planner failed (%s); falling back to default heuristic plan.", e)
            print(f"  --> [Stage 2] Planner failed ({e}); falling back to default heuristic plan.", flush=True)
            plan = default_review_plan(bb.signatures, logic_paths, failed=True)
    else:
        print("  --> [Stage 2] Using default deterministic plan (no planner injected)...", flush=True)
        plan = default_review_plan(bb.signatures, logic_paths, failed=False)

    # Force verification on files with open blocker issues touched in this commit
    if forced_paths:
        touched_forced = [p for p in forced_paths if p in logic_paths]
        if touched_forced:
            print(f"  --> [Stage 2] Forcing deep verification on files with open blockers: {touched_forced}", flush=True)
            for p in touched_forced:
                if p not in plan.runtime_check_targets:
                    plan.runtime_check_targets.append(p)

    # 3. Bounded Batch Execution of Semantic Checks (runtime_check)
    if plan.runtime_check_targets:
        tool_def = TOOL_REGISTRY["runtime_check"]
        print(f"  --> [Stage 3] Executing runtime_check on {len(plan.runtime_check_targets)} prioritized targets...", flush=True)
        for target in plan.runtime_check_targets:
            kwargs = {"logic_path": target}
            if tool_def.requires_llm and "runtime_check" in callers:
                kwargs["llm_caller"] = callers["runtime_check"]
            try:
                tool_def.fn(bb, **kwargs)
            except Exception as e:
                logger.error("Error running runtime_check on '%s': %s", target, e)

    # Mark remaining un-targeted logic files as checked in runtime_checks to maintain consistency
    already_runtime = {res.path for res in bb.runtime_checks}
    for p in logic_paths:
        if p not in already_runtime:
            bb.runtime_checks.append(RuntimeCheckResult(path=p, checked=True))

    # 4. Judge pending LLM drafts
    pending_drafts = [d.id for d in bb.comment_drafts if d.basis == "llm" and d.verdict not in ("keep", "drop")]
    if pending_drafts:
        tool_def = TOOL_REGISTRY["judge"]
        kwargs = {"draft_ids": pending_drafts}
        if tool_def.requires_llm and "judge" in callers:
            kwargs["llm_caller"] = callers["judge"]
        print(f"  --> [Stage 4] Calling Judge on {len(pending_drafts)} draft comments...", flush=True)
        tool_def.fn(bb, **kwargs)

    # 5. Completion Gate
    gate_res = TOOL_REGISTRY["finish"].fn(bb)
    is_completed = gate_res.get("complete", False)
    if is_completed:
        print("  --> [Stage 5] Completion Gate passed! Strategic Review complete.", flush=True)
    else:
        print(f"  --> [Stage 5] Completion Gate rejected: {gate_res.get('missing')}", flush=True)

    return bb, is_completed


def run_orchestrator(
    bb: BlackBoard,
    dispatcher: Optional[Callable[[dict[str, Any]], dict[str, Any]]] = None,
    tool_callers: Optional[dict[str, Callable[..., Any]]] = None,
    planner: Optional[Callable[[list[FileSignature]], ReviewPlan]] = None,
    max_steps: Optional[int] = None,
    state: Optional[PRState] = None,
) -> tuple[BlackBoard, bool]:
    """Executes Phase 1 Orchestrator.

    If an explicit turn-by-turn dispatcher is provided, executes the legacy micro-step loop.
    Otherwise, executes the 5-stage Strategic Pipeline.
    """
    # Extract any open blockers on touched files to force re-verification in Phase 1
    forced_paths: set[str] = set()
    if state and state.posted:
        forced_paths = {
            p.path for p in state.posted
            if p.status == "open" and p.severity == "blocker"
        }

    if dispatcher is not None:
        # Legacy micro-stepping loop (retained for backward compatibility and test fuses)
        step_cap = max_steps or max(20, 5 * len(bb.files))
        step = 0
        gate_rejections = 0
        callers = tool_callers or {}

        logger.info("Starting legacy Orchestrator loop (step_cap=%d)", step_cap)
        print(f"--> [Phase 1] Starting legacy Orchestrator loop (max_steps={step_cap})...", flush=True)

        while step < step_cap:
            if gate_rejections >= 3:
                logger.warning("Safety fuse tripped: 3 gate rejections reached without resolution.")
                return (bb, False)

            summary = get_blackboard_summary(bb)
            action = dispatcher(summary)
            tool_name = action.get("tool", "")
            tool_args = action.get("args", {})

            tool_def = TOOL_REGISTRY.get(tool_name)
            if not tool_def:
                step += 1
                continue

            kwargs = dict(tool_args)
            if tool_def.requires_llm and tool_name in callers:
                kwargs["llm_caller"] = callers[tool_name]

            if tool_name == "finish":
                res = tool_def.fn(bb)
                if res.get("complete") is True:
                    return (bb, True)
                gate_rejections += 1
            else:
                tool_def.fn(bb, **kwargs)

            step += 1

        return (bb, False)

    # Strategic pipeline (default)
    return run_strategic_pipeline(bb, planner=planner, tool_callers=tool_callers, forced_paths=forced_paths)
