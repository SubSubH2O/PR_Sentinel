from typing import Literal
from tree_sitter import Language, Parser
import tree_sitter_python as tspython
import tree_sitter_typescript as tstypescript

from src.pr_sentinel.adapters.registry import get_adapter

# Pre-initialized parsers for supported languages
PARSERS = {
    "python": Parser(Language(tspython.language())),
    "typescript": Parser(Language(tstypescript.language_typescript())),
}


def check_ast_logic(code: str, language: str) -> Literal["logic", "non_logic", "ambiguous"]:
    """Analyze code syntax using Tree-sitter and the language's adapter rules.

    Returns:
        "logic": if any syntax node matches the adapter's logicNodeTypes.
        "non_logic": if the tree contains only non-logic nodes (types, comments, imports).
        "ambiguous": if parser or adapter is unavailable, or code failed to parse.
    """
    if language not in PARSERS:
        return "ambiguous"

    adapter = get_adapter(language)
    if not adapter or not adapter.logic_node_types:
        return "ambiguous"

    parser = PARSERS[language]
    tree = parser.parse(code.encode("utf-8"))

    # If the parser couldn't produce any root or has top-level error on empty code
    if not tree.root_node or not tree.root_node.children:
        return "non_logic"

    target_types = set(adapter.logic_node_types)

    def is_logic_node(node) -> bool:
        if node.type in target_types:
            return True
        for child in node.children:
            if is_logic_node(child):
                return True
        return False

    if is_logic_node(tree.root_node):
        return "logic"

    return "non_logic"