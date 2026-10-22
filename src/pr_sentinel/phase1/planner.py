from typing import Optional

from src.pr_sentinel.models.review_plan import FileSignature, ReviewPlan


def default_review_plan(
    signatures: list[FileSignature],
    logic_paths: list[str],
    failed: bool = False,
) -> ReviewPlan:
    """Deterministic fallback policy that selects up to 5 logic files prioritizing

    security hints, large diffs, or new symbols.
    """
    logic_set = set(logic_paths)
    candidate_sigs = [s for s in signatures if s.path in logic_set]

    # Prioritize: 1. risk_hint present, 2. lines_added descending
    candidate_sigs.sort(
        key=lambda s: (1 if s.risk_hint else 0, s.lines_added),
        reverse=True,
    )

    targets = [s.path for s in candidate_sigs[:5]]
    exempt = [s.path for s in candidate_sigs[5:]]

    reasons: dict[str, str] = {}
    for s in candidate_sigs[:5]:
        reasons[s.path] = s.risk_hint or f"Top logic file (+{s.lines_added}/-{s.lines_deleted} lines)"
    for s in candidate_sigs[5:]:
        reasons[s.path] = "Exempted due to 5-file budget cap in deterministic fallback"

    return ReviewPlan(
        runtime_check_targets=targets,
        exempt_files=exempt,
        reasons=reasons,
        planning_failed=failed,
    )


def validate_and_bound_plan(
    plan: ReviewPlan,
    valid_logic_paths: list[str],
) -> ReviewPlan:
    """Validates that targets in ReviewPlan exist in valid_logic_paths.

    Filters out hallucinated files and caps targets to max 5.
    """
    valid_set = set(valid_logic_paths)
    validated_targets = [p for p in plan.runtime_check_targets if p in valid_set][:5]

    return ReviewPlan(
        runtime_check_targets=validated_targets,
        exempt_files=[p for p in plan.exempt_files if p in valid_set],
        reasons=plan.reasons,
        planning_failed=plan.planning_failed,
    )
