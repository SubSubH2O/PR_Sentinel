import hashlib
from typing import Optional
from pathlib import Path

from src.pr_sentinel.adapters.registry import get_adapter
from src.pr_sentinel.adapters.tree_sitter import PARSERS
from src.pr_sentinel.models.blackboard import (
    AstTestCheckResult,
    BlackBoard,
    CommentDraft,
)
from src.pr_sentinel.phase1.tools.map_tests import extract_code_from_diff


def extract_defined_symbols(code: str, language: str) -> list[str]:
    """Extracts function and method names defined in the code using Tree-sitter."""
    clean_code = extract_code_from_diff(code)
    symbols: list[str] = []

    if language in PARSERS:
        parser = PARSERS[language]
        tree = parser.parse(clean_code.encode("utf-8"))

        def visit(node):
            if node.type in ("function_definition", "function_declaration"):
                for child in node.children:
                    if child.type in ("identifier", "name"):
                        symbols.append(child.text.decode("utf-8"))
                        break
            for child in node.children:
                visit(child)

        visit(tree.root_node)

    if not symbols:
        # Fallback: simple def/function matching
        import re
        symbols = re.findall(r"(?:def|function)\s+([a-zA-Z_][a-zA-Z0-9_]*)", clean_code)

    return list(dict.fromkeys(symbols))  # Deduplicate preserving order


def ast_test_check(
    bb: BlackBoard,
    logic_path: str,
    test_file_contents: Optional[dict[str, str]] = None,
) -> dict:
    """
    Deterministically inspects test files to verify if touched symbols in logic_path
    are called, assert-tested, mocked, or skipped.
    """
    logic_dict = {lf.path: lf for lf in bb.logic_files}
    if logic_path not in logic_dict:
        return {"status": "error", "error": f"Path '{logic_path}' is not a registered logic file."}

    lf = logic_dict[logic_path]
    if "ast_test_check" not in lf.supports:
        return {"status": "error", "error": f"Language '{lf.language}' does not support ast_test_check."}

    # Find paired test file(s)
    covered = next((cf for cf in bb.covered_files if cf.logic_file == logic_path), None)
    if not covered or not covered.test_files:
        return {"status": "error", "error": f"No test files paired for logic file '{logic_path}'."}

    adapter = get_adapter(lf.language)
    skip_markers = adapter.skip_markers if adapter else []
    assertion_patterns = adapter.assertion_patterns if adapter else ["assert", "expect"]
    mock_patterns = adapter.mock_patterns if adapter else ["mock"]

    # Read diff of logic file to find touched/added symbols
    pr_file = next((f for f in bb.files if f.path == logic_path), None)
    logic_code = pr_file.diff if pr_file else ""
    symbols = extract_defined_symbols(logic_code, lf.language)
    if not symbols:
        # If no specific functions defined, use module stem
        symbols = [Path(logic_path).stem]

    file_map = {f.path: f for f in bb.files}
    checks = []

    for test_file_path in covered.test_files:
        # Get test code from provided content or PR diff
        test_code = ""
        if test_file_contents and test_file_path in test_file_contents:
            test_code = test_file_contents[test_file_path]
        elif test_file_path in file_map:
            test_code = extract_code_from_diff(file_map[test_file_path].diff)

        for symbol in symbols:
            called = symbol in test_code
            has_assertions = any(p in test_code for p in assertion_patterns)
            skipped = any(m in test_code for m in skip_markers)
            mocked = any(m in test_code for m in mock_patterns) and symbol in test_code

            res = AstTestCheckResult(
                logic_file=logic_path,
                test_file=test_file_path,
                symbol=symbol,
                called=called,
                skipped=skipped,
                has_assertions=has_assertions,
                mocked=mocked,
            )
            bb.ast_test_checks.append(res)
            checks.append(res.model_dump())

            # Emit draft if function was not called or lacks assertions
            if not called or (called and not has_assertions):
                fp = hashlib.sha256(f"not_tested:{logic_path}:{symbol}".encode()).hexdigest()[:12]
                issue_msg = (
                    f"Symbol '{symbol}' is defined but never called in test suite '{test_file_path}'."
                    if not called
                    else f"Symbol '{symbol}' is called in '{test_file_path}' but has no assertions."
                )
                draft = CommentDraft(
                    id=f"draft_untested_{fp}",
                    fingerprint=fp,
                    path=logic_path,
                    line=1,
                    category="not_tested",
                    severity="warning",
                    basis="ast",
                    issue=issue_msg,
                    evidence=f"AST analysis of '{test_file_path}' (called={called}, has_assertions={has_assertions}).",
                    suggestion=f"Add unit test cases specifically invoking and asserting the return value or side-effects of '{symbol}'.",
                    verdict="keep",
                )
                if not any(d.id == draft.id for d in bb.comment_drafts):
                    bb.comment_drafts.append(draft)

    return {"status": "ok", "checks": checks}
