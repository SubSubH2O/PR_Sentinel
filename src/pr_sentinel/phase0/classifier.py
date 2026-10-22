from pathlib import Path
from typing import Optional

from src.pr_sentinel.models.blackboard import NonLogicFile, PRFile, SkippedFile

# Common package manager lockfiles that should never be reviewed as code logic
LOCKFILE_NAMES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "Pipfile.lock",
    "Cargo.lock",
    "Gemfile.lock",
    "composer.lock",
    "go.sum",
}

# Documentation files and extensions
DOC_EXTENSIONS = {".md", ".markdown", ".txt", ".rst", ".adoc"}
DOC_NAMES = {"LICENSE", "LICENCE", "CHANGELOG", "CONTRIBUTING", "AUTHORS"}

# Static assets and media
ASSET_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    ".ico",
    ".webp",
    ".pdf",
    ".ttf",
    ".woff",
    ".woff2",
    ".csv",
}

# Configuration and environment files
CONFIG_EXTENSIONS = {".toml", ".yaml", ".yml", ".json", ".ini", ".cfg", ".conf"}
CONFIG_NAMES = {
    ".gitignore",
    ".gitattributes",
    ".dockerignore",
    ".editorconfig",
    ".env.example",
    ".gitleaks.toml",
}


def classify_by_rules(file: PRFile) -> Optional[SkippedFile | NonLogicFile]:
    """Classify a PR file using deterministic path, name, and extension rules.

    Returns:
        SkippedFile: if the file was deleted or is a machine-generated lockfile.
        NonLogicFile: if the file is documentation, assets, or static text.
        None: if the file requires AST inspection (e.g. source code).
    """
    # 1. Deleted files are skipped
    if file.status in ("deleted", "removed"):
        return SkippedFile(path=file.path, reason="deleted")

    path_obj = Path(file.path)
    file_name = path_obj.name
    suffix = path_obj.suffix.lower()

    # 2. Machine-generated lockfiles are skipped
    if file_name in LOCKFILE_NAMES:
        return SkippedFile(path=file.path, reason="lockfile")

    # 3. Documentation is non-logic
    if suffix in DOC_EXTENSIONS or file_name.upper() in DOC_NAMES:
        return NonLogicFile(path=file.path, by="rule")

    # 4. Images and static media assets are non-logic
    if suffix in ASSET_EXTENSIONS:
        return NonLogicFile(path=file.path, by="rule")

    # 5. Configuration, metadata, and environment files are non-logic
    if suffix in CONFIG_EXTENSIONS or file_name in CONFIG_NAMES or file_name.startswith(".env."):
        return NonLogicFile(path=file.path, by="rule")

    # 6. Test files are non-logic (they provide tests, but do not require tests)
    path_lower = file.path.lower()
    if (
        "test" in path_lower
        or "spec" in path_lower
        or file_name.startswith("test_")
        or file_name.endswith(("_test.py", ".test.ts", ".spec.ts", ".test.js", ".spec.js"))
    ):
        return NonLogicFile(path=file.path, by="rule")

    # 7. Package init and pure interface/protocol files are non-logic
    if (
        file_name == "__init__.py"
        or file_name in ("protocols.py", "types.py", "interfaces.py")
        or file_name.endswith(("_protocol.py", "_types.py", "_interfaces.py", ".d.ts"))
    ):
        return NonLogicFile(path=file.path, by="rule")

    # Pass to AST inspection
    return None