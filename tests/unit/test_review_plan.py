import pytest
from pydantic import ValidationError

from src.pr_sentinel.models.review_plan import FileSignature, ReviewPlan


def test_file_signature_defaults():
    sig = FileSignature(path="src/auth.py")
    assert sig.path == "src/auth.py"
    assert sig.change_type == "unknown"
    assert sig.lines_added == 0
    assert sig.lines_deleted == 0
    assert sig.changed_symbols == []
    assert sig.new_symbols == []
    assert sig.imports_added == []
    assert sig.extraction_status == "complete"


def test_review_plan_deduplication():
    # Direct classmethod call for explicit coverage
    deduped = ReviewPlan.deduplicate_targets(["src/a.py", "src/b.py", "src/a.py"])
    assert deduped == ["src/a.py", "src/b.py"]

    plan = ReviewPlan(
        runtime_check_targets=["src/a.py", "src/b.py", "src/a.py", "src/b.py"],
        reasons={"src/a.py": "auth logic"},
    )
    assert plan.runtime_check_targets == ["src/a.py", "src/b.py"]


def test_review_plan_cap_exceeded():
    # If 6 unique items are passed, max_length=5 raises ValidationError
    with pytest.raises(ValidationError):
        ReviewPlan(
            runtime_check_targets=[f"src/{i}.py" for i in range(6)]
        )


def test_review_plan_fallback_flag():
    plan = ReviewPlan(
        runtime_check_targets=["src/main.py"],
        planning_failed=True,
    )
    assert plan.planning_failed is True
