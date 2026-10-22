from src.pr_sentinel.models.blackboard import BlackBoard
from src.pr_sentinel.phase1.gate import evaluate_completion_gate


def finish(bb: BlackBoard) -> dict:
    """
    Completion gate tool called by the orchestrator to conclude Phase 1.
    Evaluates all required outcomes. If rejected, returns the specific missing requirements.
    """
    is_complete, missing = evaluate_completion_gate(bb)
    if is_complete:
        return {"status": "ok", "complete": True, "message": "All required Phase 1 outcomes satisfied."}
    else:
        return {
            "status": "rejected",
            "complete": False,
            "error": "Completion gate rejected: required outcomes are missing.",
            "missing": missing,
        }
