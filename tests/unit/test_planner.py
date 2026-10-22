from src.pr_sentinel.models.review_plan import FileSignature, ReviewPlan
from src.pr_sentinel.phase1.planner import default_review_plan, validate_and_bound_plan


def test_default_review_plan_prioritization():
    sigs = [
        FileSignature(path="src/util.py", lines_added=200),
        FileSignature(path="src/auth.py", lines_added=50, risk_hint="Security/Auth sensitive module"),
        FileSignature(path="src/helper.py", lines_added=10),
    ]
    logic_paths = ["src/util.py", "src/auth.py", "src/helper.py"]

    plan = default_review_plan(sigs, logic_paths)

    # Auth file must be prioritized first despite having fewer lines
    assert plan.runtime_check_targets[0] == "src/auth.py"
    assert "src/util.py" in plan.runtime_check_targets
    assert len(plan.runtime_check_targets) == 3


def test_default_review_plan_caps_at_five():
    sigs = [FileSignature(path=f"src/file_{i}.py", lines_added=i) for i in range(10)]
    logic_paths = [f"src/file_{i}.py" for i in range(10)]

    plan = default_review_plan(sigs, logic_paths)

    assert len(plan.runtime_check_targets) == 5
    assert len(plan.exempt_files) == 5
    assert plan.planning_failed is False


def test_validate_and_bound_plan_filters_hallucinations():
    plan = ReviewPlan(
        runtime_check_targets=["src/real.py", "src/hallucinated.py"],
        exempt_files=["src/fake.py"],
        reasons={"src/real.py": "important"},
    )
    valid_paths = ["src/real.py", "src/other.py"]

    bounded = validate_and_bound_plan(plan, valid_paths)

    assert bounded.runtime_check_targets == ["src/real.py"]
    assert bounded.exempt_files == []
