from src.pr_sentinel.models.blackboard import BlackBoard


def evaluate_completion_gate(bb: BlackBoard) -> tuple[bool, list[str]]:
    """
    Evaluates whether the blackboard meets all completion criteria to finish Phase 1.
    Returns (is_complete, missing_items).
    """
    missing: list[str] = []

    # 1. Every secret candidate has a verdict
    verdict_ids = {v.id for v in bb.secret_verdicts}
    for candidate in bb.secret_candidates:
        if candidate.id not in verdict_ids:
            missing.append(f"Secret candidate '{candidate.id}' ({candidate.masked}) has no verdict.")

    # 2. Every PR file is in exactly one of skipped, non_logic_files, logic_files
    skipped_paths = {f.path for f in bb.skipped}
    non_logic_paths = {f.path for f in bb.non_logic_files}
    logic_paths = {f.path for f in bb.logic_files}

    for pr_file in bb.files:
        path = pr_file.path
        matches = (
            (1 if path in skipped_paths else 0)
            + (1 if path in non_logic_paths else 0)
            + (1 if path in logic_paths else 0)
        )
        if matches == 0:
            missing.append(f"File '{path}' is unclassified (not in skipped, non-logic, or logic).")
        elif matches > 1:
            missing.append(f"File '{path}' is placed in multiple classification buckets.")

    # 3. Every logic file is in exactly one of covered_files / missing_tests
    covered_dict = {cf.logic_file: cf for cf in bb.covered_files}
    missing_test_dict = {mt.path: mt for mt in bb.missing_tests}
    logic_dict = {lf.path: lf for lf in bb.logic_files}

    for logic_path, lf in logic_dict.items():
        is_covered = logic_path in covered_dict
        is_missing = logic_path in missing_test_dict

        if not is_covered and not is_missing:
            missing.append(f"Logic file '{logic_path}' has no test mapping (neither covered nor missing).")
        elif is_covered and is_missing:
            missing.append(f"Logic file '{logic_path}' is marked as both covered and missing test.")

    # 4. Every coveredFile is verified
    for cf in bb.covered_files:
        lf = logic_dict.get(cf.logic_file)
        if lf and lf.language != "unknown" and not cf.verified_by_ast:
            missing.append(f"Covered file '{cf.logic_file}' requires AST verification for language '{lf.language}'.")

    # 5. Every missingTest entry has searched[] containing pr_files and a default branch source
    for mt in bb.missing_tests:
        has_pr_files = "pr_files" in mt.searched
        has_default_branch = any("default_branch" in s for s in mt.searched)
        if not (has_pr_files and has_default_branch):
            missing.append(f"MissingTest for '{mt.path}' must search both pr_files and default branch sources.")

    # 6. Every covered pair has an ast_test_check result if supported
    checked_test_files = {res.logic_file for res in bb.ast_test_checks}
    for cf in bb.covered_files:
        lf = logic_dict.get(cf.logic_file)
        if lf and "ast_test_check" in lf.supports and cf.logic_file not in checked_test_files:
            missing.append(f"Covered file '{cf.logic_file}' missing required 'ast_test_check' outcome.")

    # 7. Every logic file has an async_check result if supported
    async_checked_files = {res.path for res in bb.async_checks}
    for logic_path, lf in logic_dict.items():
        if "async_check" in lf.supports and logic_path not in async_checked_files:
            missing.append(f"Logic file '{logic_path}' missing required 'async_check' outcome.")

    # 8. Every draft with basis: llm has a judge verdict
    for draft in bb.comment_drafts:
        if draft.basis == "llm" and draft.verdict not in ("keep", "drop"):
            missing.append(f"LLM draft '{draft.id}' has no judge verdict (keep/drop).")

    return (len(missing) == 0, missing)
