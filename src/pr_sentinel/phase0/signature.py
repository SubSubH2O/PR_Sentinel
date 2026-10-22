import re
from typing import Literal, Optional

from src.pr_sentinel.adapters.tree_sitter import PARSERS
from src.pr_sentinel.models.review_plan import FileSignature

_PY_IMPORT_RE = re.compile(r"^\+\s*(?:from\s+[\w\.]+\s+import\s+[\w\.,\s]+|import\s+[\w\.,\s]+)")
_TS_IMPORT_RE = re.compile(r"^\+\s*(?:import\s+.+from\s+['\"][^'\"]+['\"]|const\s+.+=\s*require\(['\"][^'\"]+['\"]\))")
_REGEX_SYMBOL_RE = re.compile(r"^\+\s*(?:async\s+def|def|class|function)\s+([A-Za-z0-9_]+)")


def _extract_diff_stats(diff: str) -> tuple[int, int, list[str]]:
    """Counts added and deleted lines, and extracts newly added import statements."""
    added = 0
    deleted = 0
    imports = []

    for line in diff.splitlines():
        if line.startswith("+++") or line.startswith("---"):
            continue
        if line.startswith("+"):
            added += 1
            stripped = line[1:].strip()
            if _PY_IMPORT_RE.match(line) or _TS_IMPORT_RE.match(line):
                imports.append(stripped)
        elif line.startswith("-"):
            deleted += 1

    return added, deleted, imports


def _extract_tree_sitter_symbols(code: str, language: str) -> list[str]:
    """Extracts top-level and method definitions from code using Tree-sitter."""
    if language not in PARSERS:
        return []

    parser = PARSERS[language]
    try:
        tree = parser.parse(code.encode("utf-8"))
        if not tree.root_node:
            return []

        symbols = []
        target_types = {
            "function_definition",
            "class_definition",
            "function_declaration",
            "method_definition",
        }

        def traverse(node):
            if node.type in target_types:
                # Find the identifier node
                for child in node.children:
                    if child.type in ("identifier", "name", "property_identifier"):
                        name = child.text.decode("utf-8", errors="replace")
                        # Skip private and dunder symbols (_...) to keep signature compact
                        if name and not name.startswith("_") and name not in symbols:
                            symbols.append(name)
                        break
            for child in node.children:
                traverse(child)

        traverse(tree.root_node)
        return symbols
    except Exception:
        return []


def _extract_symbols(diff: str, language: str) -> list[str]:
    """Extracts symbols defined or modified in the added diff lines."""
    added_lines = [
        line[1:]
        for line in diff.splitlines()
        if line.startswith("+") and not line.startswith("+++")
    ]
    added_code = "\n".join(added_lines)

    symbols = []
    if language in PARSERS:
        symbols = _extract_tree_sitter_symbols(added_code, language)

    # Fallback to regex if Tree-sitter returned nothing or language not supported
    if not symbols:
        for line in diff.splitlines():
            m = _REGEX_SYMBOL_RE.match(line)
            if m:
                sym = m.group(1)
                if sym not in symbols:
                    symbols.append(sym)

    return symbols


def extract_file_signature(
    path: str,
    status: str,
    diff: str,
    change_type: Literal["logic", "test", "config", "doc", "unknown"] = "unknown",
    language: str = "unknown",
    has_secret_candidate: bool = False,
) -> FileSignature:
    """Extracts a compact, diff-free FileSignature from file metadata and diff."""
    added, deleted, imports = _extract_diff_stats(diff)
    symbols = _extract_symbols(diff, language)

    changed_symbols = []
    new_symbols = []
    if status == "added":
        new_symbols = symbols
    else:
        changed_symbols = symbols

    # Derive compact risk hint
    risk_hint: Optional[str] = None
    if has_secret_candidate:
        risk_hint = "Credential candidate detected"
    elif any(k in path.lower() for k in ("auth", "security", "token", "crypto", "permission")):
        risk_hint = "Security/Auth sensitive module"
    elif change_type == "logic" and added > 100:
        risk_hint = "Large logic addition (>100 lines)"

    status_str: Literal["complete", "partial", "failed"] = (
        "complete" if language in PARSERS else "partial"
    )

    return FileSignature(
        path=path,
        change_type=change_type,
        lines_added=added,
        lines_deleted=deleted,
        changed_symbols=changed_symbols,
        new_symbols=new_symbols,
        imports_added=imports,
        risk_hint=risk_hint,
        extraction_status=status_str,
    )
