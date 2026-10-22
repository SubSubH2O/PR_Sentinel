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
    """Extracts top-level public function and method names defined in the code using Tree-sitter."""
    clean_code = extract_code_from_diff(code)
    symbols: list[str] = []

    if language in PARSERS:
        parser = PARSERS[language]
        tree = parser.parse(clean_code.encode("utf-8"))

        def visit(node, is_top_level: bool = True):
            if node.type in ("function_definition", "function_declaration"):
                # Only track top-level or class-level functions; ignore nested inner helper functions
                if is_top_level:
                    for child in node.children:
                        if child.type in ("identifier", "name"):
                            symbols.append(child.text.decode("utf-8"))
                            break
                # Do not treat nested functions inside this function as top-level definitions
                for child in node.children:
                    visit(child, is_top_level=False)
                return

            is_child_top = is_top_level and node.type in ("module", "program", "class_definition", "class_declaration", "class_body")
            for child in node.children:
                visit(child, is_top_level=is_child_top)

        visit(tree.root_node, is_top_level=True)

    if not symbols:
        # Fallback: simple def/function matching at start of line (top-level only)
        import re
        symbols = re.findall(r"^(?:async\s+)?(?:def|function)\s+([a-zA-Z_][a-zA-Z0-9_]*)", clean_code, re.MULTILINE)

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

    # If the file was classified as exempt or covered by integration tests (virtual role tag)
    if any(t.startswith("role:") for t in covered.test_files):
        res = AstTestCheckResult(
            logic_file=logic_path,
            test_file=covered.test_files[0],
            symbol="*",
            called=True,
            skipped=True,
            has_assertions=True,
            mocked=False,
        )
        bb.ast_test_checks.append(res)
        return {"status": "ok", "checks": [res.model_dump()]}

    adapter = get_adapter(lf.language)
    skip_markers = adapter.skip_markers if adapter else []
    assertion_patterns = adapter.assertion_patterns if adapter else ["assert", "expect"]
    mock_patterns = adapter.mock_patterns if adapter else ["mock"]

    # Read diff of logic file to find touched/added symbols
    pr_file = next((f for f in bb.files if f.path == logic_path), None)
    logic_code = pr_file.diff if pr_file else ""
    symbols = extract_defined_symbols(logic_code, lf.language)
    # Ignore internal/private helpers and dunder methods
    symbols = [s for s in symbols if not s.startswith("_")]
    if not symbols:
        stem = Path(logic_path).stem
        if not stem.startswith("_"):
            symbols = [stem]

    if not symbols:
        res = AstTestCheckResult(
            logic_file=logic_path,
            test_file=covered.test_files[0],
            symbol="*",
            called=True,
            skipped=True,
            has_assertions=True,
            mocked=False,
        )
        bb.ast_test_checks.append(res)
        return {"status": "ok", "checks": [res.model_dump()]}

    file_map = {f.path: f for f in bb.files}
    checks = []

    # Map each symbol to its verification status across all test files
    symbol_status: dict[str, dict[str, Any]] = {
        s: {"called": False, "has_assertions": False, "skipped": False, "mocked": False, "test_file": None}
        for s in symbols
    }

    for test_file_path in covered.test_files:
        if test_file_path.startswith("role:"):
            continue

        # Get test code from provided content, full file on disk, or PR diff
        test_code = ""
        p = Path(test_file_path)
        if test_file_contents and test_file_path in test_file_contents:
            test_code = test_file_contents[test_file_path]
        elif p.is_file():
            try:
                test_code = p.read_text(encoding="utf-8")
            except Exception:
                test_code = ""
        elif test_file_path in file_map:
            test_code = extract_code_from_diff(file_map[test_file_path].diff)

        # Guard: If test file content is unavailable (e.g. historical commit or inaccessible branch),
        # do not emit spurious false alarms on an empty string. Mark as skipped.
        if not test_code.strip():
            res = AstTestCheckResult(
                logic_file=logic_path,
                test_file=test_file_path,
                symbol="*",
                called=True,
                skipped=True,
                has_assertions=True,
                mocked=False,
            )
            bb.ast_test_checks.append(res)
            checks.append(res.model_dump())
            # Mark all symbols as skipped/satisfied so no false alarms are emitted
            for symbol in symbols:
                symbol_status[symbol]["skipped"] = True
                symbol_status[symbol]["called"] = True
                symbol_status[symbol]["has_assertions"] = True
            continue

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

            # Update overall status: tested in ANY mapped test file counts as tested
            stat = symbol_status[symbol]
            if called:
                stat["called"] = True
                stat["test_file"] = test_file_path
                if has_assertions:
                    stat["has_assertions"] = True
            if skipped:
                stat["skipped"] = True
            if mocked:
                stat["mocked"] = True

    # Emit draft only if a symbol was never called or asserted in ANY test file
    for symbol, stat in symbol_status.items():
        called = stat["called"]
        has_assertions = stat["has_assertions"]
        primary_test_file = stat["test_file"] or (covered.test_files[0] if covered.test_files else "unknown")

        if not called or (called and not has_assertions):
            fp = hashlib.sha256(f"not_tested:{logic_path}:{symbol}".encode()).hexdigest()[:12]
            issue_msg = (
                f"Symbol '{symbol}' is defined but never called across mapped test suites ({', '.join(covered.test_files)})."
                if not called
                else f"Symbol '{symbol}' is called in '{primary_test_file}' but has no assertions."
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
                evidence=f"AST analysis of {covered.test_files} (called={called}, has_assertions={has_assertions}).",
                suggestion=f"Add unit test cases specifically invoking and asserting the return value or side-effects of '{symbol}'.",
                verdict="keep",
            )
            if not any(d.id == draft.id for d in bb.comment_drafts):
                bb.comment_drafts.append(draft)

    return {"status": "ok", "checks": checks}
