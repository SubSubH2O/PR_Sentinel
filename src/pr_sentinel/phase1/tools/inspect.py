from src.pr_sentinel.models.blackboard import BlackBoard


def get_diff(bb: BlackBoard, path: str) -> dict:
    """Returns the redacted diff for a given PR file."""
    f = next((file for file in bb.files if file.path == path), None)
    if not f:
        return {"status": "error", "error": f"File '{path}' not found in PR."}
    return {"status": "ok", "path": path, "diff": f.diff}


def get_blackboard_summary(bb: BlackBoard) -> dict:
    """
    Returns a compact summary of current blackboard state for the orchestrator.
    Minimizes context usage while exposing pending work.
    """
    classified_paths = (
        {f.path for f in bb.skipped}
        | {f.path for f in bb.non_logic_files}
        | {f.path for f in bb.logic_files}
    )
    unclassified = [f.path for f in bb.files if f.path not in classified_paths]

    unresolved_secrets = [
        c.id for c in bb.secret_candidates
        if c.id not in {v.id for v in bb.secret_verdicts}
    ]

    mapped_logic = {cf.logic_file for cf in bb.covered_files} | {mt.path for mt in bb.missing_tests}
    unmapped_logic = [lf.path for lf in bb.logic_files if lf.path not in mapped_logic]

    pending_ast_checks = [
        cf.logic_file for cf in bb.covered_files
        if cf.logic_file not in {r.logic_file for r in bb.ast_test_checks}
    ]

    pending_async_checks = [
        lf.path for lf in bb.logic_files
        if "async_check" in lf.supports and lf.path not in {r.path for r in bb.async_checks}
    ]

    pending_runtime_checks = [
        lf.path for lf in bb.logic_files
        if lf.path not in {r.path for r in bb.runtime_checks}
    ]

    pending_judge = [
        d.id for d in bb.comment_drafts
        if d.basis == "llm" and d.verdict not in ("keep", "drop")
    ]

    return {
        "status": "ok",
        "pr_id": bb.meta.pr_id,
        "files_total": len(bb.files),
        "unclassified_files": unclassified,
        "unresolved_secrets": unresolved_secrets,
        "unmapped_logic_files": unmapped_logic,
        "pending_ast_test_checks": pending_ast_checks,
        "pending_async_checks": pending_async_checks,
        "pending_runtime_checks": pending_runtime_checks,
        "pending_judge_drafts": pending_judge,
        "comment_drafts_count": len(bb.comment_drafts),
    }
