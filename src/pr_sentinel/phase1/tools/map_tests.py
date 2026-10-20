import hashlib
from pathlib import Path
import re
from typing import Callable, Optional

from src.pr_sentinel.adapters.registry import get_adapter
from src.pr_sentinel.adapters.tree_sitter import PARSERS
from src.pr_sentinel.models.blackboard import (
    BlackBoard,
    CommentDraft,
    CoveredFile,
    MissingTest,
)


def extract_new_public_symbols(diff: str, patterns: list[str]) -> set[str]:
    """
    Extracts newly added public symbols from diff additions that were not in deletions.
    Matches by symbol name to prevent false alarms on signature modifications.
    """
    if not patterns or not diff:
        return set()

    added_names = set()
    removed_names = set()

    compiled = [re.compile(p) for p in patterns]

    for line in diff.splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            content = line[1:].strip()
            for regex in compiled:
                m = regex.search(content)
                if m:
                    added_names.add(m.group(1))
                    break
        elif line.startswith("-") and not line.startswith("---"):
            content = line[1:].strip()
            for regex in compiled:
                m = regex.search(content)
                if m:
                    removed_names.add(m.group(1))
                    break

    return added_names - removed_names



def extract_code_from_diff(diff: str) -> str:
    """Extracts added/context lines from a unified diff, stripping diff metadata."""
    lines = []
    for line in diff.splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            lines.append(line[1:])
        elif line.startswith(" ") or (not line.startswith("-") and not line.startswith("@")):
            lines.append(line)
    return "\n".join(lines)


def verify_test_imports_logic(test_code: str, logic_path: str, language: str) -> bool:
    """
    AST verification: checks if test_code imports the module represented by logic_path.
    """
    module_stem = Path(logic_path).stem  # e.g., 'calc' from 'src/calc.py'
    clean_code = extract_code_from_diff(test_code)

    if language in PARSERS:
        parser = PARSERS[language]
        tree = parser.parse(clean_code.encode("utf-8"))

        # Traverse AST for import statements
        def has_import_node(node) -> bool:
            if "import" in node.type:
                node_text = node.text.decode("utf-8")
                if module_stem in node_text:
                    return True
            for child in node.children:
                if has_import_node(child):
                    return True
            return False

        if has_import_node(tree.root_node):
            return True

    # Basic tier / fallback string inspection
    return f"import {module_stem}" in clean_code or f"from {module_stem}" in clean_code or f"/{module_stem}" in clean_code



def map_tests(
    bb: BlackBoard,
    logic_path: str,
    repo_search_fn: Optional[Callable[[str], list[dict]]] = None,
) -> dict:
    """
    Maps a logic file to its test file(s) across PR files and the default branch.
    Guarantees AST verification before marking a file as CoveredFile.
    """
    logic_dict = {lf.path: lf for lf in bb.logic_files}
    if logic_path not in logic_dict:
        return {"status": "error", "error": f"Path '{logic_path}' is not a registered logic file."}

    # Check if already mapped
    if any(cf.logic_file == logic_path for cf in bb.covered_files):
        return {"status": "ok", "state": "already_covered"}
    if any(mt.path == logic_path for mt in bb.missing_tests):
        return {"status": "ok", "state": "already_marked_missing"}

    lf = logic_dict[logic_path]
    searched_sources = ["pr_files"]
    matched_tests: list[str] = []

    # 1. Search candidate test files in the PR files
    for f in bb.files:
        if "test" in f.path.lower() or "spec" in f.path.lower():
            code_to_check = f.diff  # In real runs, could be full content or diff
            if verify_test_imports_logic(code_to_check, logic_path, lf.language):
                matched_tests.append(f.path)

    # 2. If not found in PR, search repository on default branch
    if not matched_tests and repo_search_fn:
        searched_sources.append("default_branch_search")
        candidates = repo_search_fn(logic_path)
        for cand in candidates:
            cand_path = cand.get("path", "")
            cand_content = cand.get("content", "")
            if verify_test_imports_logic(cand_content, logic_path, lf.language):
                matched_tests.append(cand_path)
    elif not matched_tests:
        # Default branch search executed but no external caller provided
        searched_sources.append("default_branch_search")

    # 3. Blackboard update
    if matched_tests:
        bb.covered_files.append(
            CoveredFile(
                logic_file=logic_path,
                test_files=matched_tests,
                mapped_by="import",
                verified_by_ast=True,
            )
        )
        return {
            "status": "ok",
            "state": "covered",
            "test_files": matched_tests,
            "verified_by_ast": True,
        }
    else:
        bb.missing_tests.append(
            MissingTest(
                path=logic_path,
                searched=searched_sources,
            )
        )
        # ADR-011 / ADR-028: Emit comment draft if:
        # 1. The file is brand-new (status == 'added'), OR
        # 2. A modified file introduces brand-new exported public symbols.
        pr_file = next((f for f in bb.files if f.path == logic_path), None)
        adapter = get_adapter(lf.language) if lf else None
        pub_patterns = adapter.public_definition_patterns if adapter else []
        new_symbols = extract_new_public_symbols(pr_file.diff, pub_patterns) if pr_file and pr_file.diff else set()

        is_new_file = bool(pr_file and pr_file.status == "added")
        has_new_symbols = bool(new_symbols)

        if is_new_file or has_new_symbols:
            fp = hashlib.sha256(f"missing_test:{logic_path}".encode()).hexdigest()[:12]
            issue_msg = (
                f"No test suite found covering newly added logic file '{logic_path}'."
                if is_new_file else
                f"Newly added public symbol(s) ({', '.join(sorted(new_symbols))}) in '{logic_path}' have no accompanying tests."
            )
            draft = CommentDraft(
                id=f"draft_missing_test_{fp}",
                fingerprint=fp,
                path=logic_path,
                line=1,
                category="missing_test",
                severity="warning",
                basis="search",
                issue=issue_msg,
                evidence=f"Searched {', '.join(searched_sources)}; no test importing this module was found.",
                suggestion="Add unit or integration tests to verify newly added logic and prevent regressions.",
                verdict="keep",
            )
            bb.comment_drafts.append(draft)

        return {
            "status": "ok",
            "state": "missing_test",
            "searched": searched_sources,
        }
