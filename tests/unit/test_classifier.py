from src.pr_sentinel.models.blackboard import NonLogicFile, PRFile, SkippedFile
from src.pr_sentinel.phase0.classifier import classify_by_rules


def test_classify_deleted_file():
    file = PRFile(path="src/old.py", status="deleted", blob_sha="123")
    result = classify_by_rules(file)
    assert isinstance(result, SkippedFile)
    assert result.reason == "deleted"
    assert result.path == "src/old.py"


def test_classify_lockfile():
    for name in ["package-lock.json", "poetry.lock", "yarn.lock"]:
        file = PRFile(path=f"frontend/{name}", status="modified", blob_sha="123")
        result = classify_by_rules(file)
        assert isinstance(result, SkippedFile)
        assert result.reason == "lockfile"


def test_classify_documentation():
    for path in ["README.md", "docs/architecture.rst", "LICENSE", "notes.txt"]:
        file = PRFile(path=path, status="modified", blob_sha="123")
        result = classify_by_rules(file)
        assert isinstance(result, NonLogicFile)
        assert result.by == "rule"
        assert result.path == path


def test_classify_assets():
    for path in ["assets/logo.png", "favicon.ico", "data.csv"]:
        file = PRFile(path=path, status="added", blob_sha="123")
        result = classify_by_rules(file)
        assert isinstance(result, NonLogicFile)
        assert result.by == "rule"


def test_classify_code_returns_none_for_ast_inspection():
    for path in ["src/calc.py", "src/auth.ts", "main.go"]:
        file = PRFile(path=path, status="modified", blob_sha="123")
        assert classify_by_rules(file) is None
