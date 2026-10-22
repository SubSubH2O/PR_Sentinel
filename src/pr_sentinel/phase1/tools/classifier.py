from typing import Callable, Literal, Optional
from pydantic import BaseModel, Field

from src.pr_sentinel.models.blackboard import (
    BlackBoard,
    LogicFile,
    NonLogicFile,
    SkippedFile,
)


class ClassifierResponse(BaseModel):
    category: Literal["logic", "non_logic", "skipped"]
    reflection: str = Field(default="", description="Short reasoning for classification")


def run_classifier(
    bb: BlackBoard,
    paths: list[str],
    llm_caller: Optional[Callable[[str], ClassifierResponse]] = None,
) -> dict:
    """
    Classifies ambiguous files into logic, non_logic, or skipped.
    """
    if not paths:
        return {"status": "error", "error": "No file paths provided to classify."}

    file_map = {f.path: f for f in bb.files}
    missing_paths = [p for p in paths if p not in file_map]
    if missing_paths:
        return {
            "status": "error",
            "error": f"Unknown file path(s): {', '.join(missing_paths)}.",
        }

    # Check for already classified files
    already_classified = (
        {f.path for f in bb.skipped}
        | {f.path for f in bb.non_logic_files}
        | {f.path for f in bb.logic_files}
    )

    results = []

    for path in paths:
        if path in already_classified:
            results.append({"path": path, "status": "skipped", "reason": "Already classified"})
            continue

        pr_file = file_map[path]
        prompt = (
            f"File: {path}\n"
            f"Diff:\n{pr_file.diff[:1500]}\n\n"
            "Classify this file into one of the following categories:\n"
            "- 'logic': Executable code containing algorithms, business rules, routing, or control flow.\n"
            "- 'non_logic': Documentation, types/interfaces, pure configuration, or styling.\n"
            "- 'skipped': Generated files, build artifacts, or minified assets.\n\n"
            "If unsure, classify as 'non_logic'."
        )

        if llm_caller:
            try:
                resp = llm_caller(prompt)
            except Exception:
                resp = ClassifierResponse(
                    category="non_logic",
                    reflection="Classification failed; defaulted to non_logic",
                )
        else:
            resp = ClassifierResponse(
                category="non_logic",
                reflection="Default classification without LLM",
            )

        if resp.category == "logic":
            bb.logic_files.append(
                LogicFile(
                    path=path,
                    by="llm",
                    language=pr_file.language,
                    supports=[],  # LLM-classified files use basic tier (no AST assumptions)
                    reason=resp.reflection,
                )
            )
        elif resp.category == "non_logic":
            bb.non_logic_files.append(NonLogicFile(path=path, by="llm"))
        elif resp.category == "skipped":
            bb.skipped.append(SkippedFile(path=path, reason=resp.reflection or "classified by llm"))

        already_classified.add(path)
        results.append({
            "path": path,
            "category": resp.category,
            "reflection": resp.reflection,
        })

    return {"status": "ok", "classifications": results}
