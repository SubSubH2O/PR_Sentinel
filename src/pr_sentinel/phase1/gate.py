from src.pr_sentinel.models.blackboard import BlackBoard


def evaluate_completion_gate(blackboard: BlackBoard) -> tuple[bool, list[str]]:
    """
    Evaluates system invariants before review comments can be rendered or published.
    Returns (True, []) if all checks pass, else (False, list_of_violations).
    """
    violations: list[str] = []

    # Invariant 1: Zero Pending Files
    pending_files = [f.path for f in blackboard.pending_files]
    if pending_files:
        violations.append(f"Incomplete file review: {len(pending_files)} file(s) still PENDING ({', '.join(pending_files[:3])})")

    # Inspect all findings across all files
    for file_rec in blackboard.files.values():
        for finding in file_rec.findings:
            # Invariant 2: Zero Dangling Findings
            if finding.final_status == "NEEDS_DEFENSE":
                violations.append(f"Dangling finding: [{finding.id}] on {file_rec.path}:{finding.line} is still in NEEDS_DEFENSE")

            # Invariant 3: Judge Adjudication Accountability
            if finding.defense and finding.defense.status == "REFUTED":
                if not finding.judge or finding.judge.verdict not in ("KEEP", "DROP"):
                    violations.append(f"Unadjudicated finding: [{finding.id}] on {file_rec.path}:{finding.line} was refuted but lacks Judge verdict")

            # Invariant 4: Actionable Fix Guarantee for Confirmed Semantic Findings
            if finding.final_status == "CONFIRMED" and finding.source_layer == "layer2_reviewer":
                if finding.judge and finding.judge.verdict == "KEEP" and not finding.actionable_fix:
                    violations.append(f"Missing actionable fix: [{finding.id}] on {file_rec.path}:{finding.line} was kept by Judge but lacks actionable_fix")

    is_passed = len(violations) == 0
    return is_passed, violations
