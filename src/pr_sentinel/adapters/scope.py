import os
from typing import Any
from tree_sitter import Language, Node, Parser

import tree_sitter_python as tspython
import tree_sitter_typescript as tstypescript
import tree_sitter_go as tsgo
import tree_sitter_rust as tsrust
import tree_sitter_java as tsjava

# Initialize language grammars
LANGUAGES: dict[str, Language] = {
    "python": Language(tspython.language()),
    "typescript": Language(tstypescript.language_typescript()),
    "go": Language(tsgo.language()),
    "rust": Language(tsrust.language()),
    "java": Language(tsjava.language()),
}

# Node types that represent functions/methods across languages
FUNCTION_NODE_TYPES = {
    # Python
    "function_definition",
    # TypeScript / JavaScript
    "function_declaration",
    "method_definition",
    "arrow_function",
    # Go
    "function_declaration",
    "method_declaration",
    # Rust
    "function_item",
    # Java
    "method_declaration",
    "constructor_declaration",
}

# Node types that represent classes/types/structs
CLASS_NODE_TYPES = {
    # Python
    "class_definition",
    # TypeScript
    "class_declaration",
    # Go
    "type_declaration",
    # Rust
    "impl_item",
    "struct_item",
    # Java
    "class_declaration",
    "interface_declaration",
    "record_declaration",
}

EXTENSION_TO_LANG: dict[str, str] = {
    ".py": "python",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".js": "typescript",
    ".jsx": "typescript",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
}


def get_parser_for_path(file_path: str) -> Parser | None:
    """Returns the Tree-sitter parser for the given file extension, or None if unsupported."""
    _, ext = os.path.splitext(file_path.lower())
    lang_name = EXTENSION_TO_LANG.get(ext)
    if not lang_name or lang_name not in LANGUAGES:
        return None
    return Parser(LANGUAGES[lang_name])


def _slice_window(file_content: str, line_number: int, radius: int = 25) -> str:
    """Fallback: slices +/- radius lines around line_number."""
    lines = file_content.splitlines()
    if not lines:
        return ""
    start = max(0, line_number - radius - 1)
    end = min(len(lines), line_number + radius)
    return "\n".join(lines[start:end])


def _get_node_text(node: Node, source_bytes: bytes) -> str:
    """Extracts raw string text from a Tree-sitter AST node."""
    return source_bytes[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def get_enclosing_scope(file_path: str, file_content: str, line_number: int) -> str:
    """
    Extracts the AST enclosing method/function and class declaration header using Tree-sitter.
    Falls back to a +/- 25 line window for module-level code or unsupported languages.
    """
    if not file_content or not file_content.strip() or line_number <= 0:
        return ""

    parser = get_parser_for_path(file_path)
    if not parser:
        return _slice_window(file_content, line_number, radius=25)

    source_bytes = file_content.encode("utf-8")
    try:
        tree = parser.parse(source_bytes)
    except Exception:
        return _slice_window(file_content, line_number, radius=25)

    # 1-based line to 0-based Tree-sitter point (row, col)
    row = max(0, line_number - 1)
    target_node = tree.root_node.descendant_for_point_range((row, 0), (row, 1000))

    if not target_node:
        return _slice_window(file_content, line_number, radius=25)

    # Traverse upward to find the closest enclosing function/method
    current = target_node
    enclosing_function: Node | None = None
    enclosing_class: Node | None = None

    while current:
        if current.type in FUNCTION_NODE_TYPES and not enclosing_function:
            enclosing_function = current
        elif current.type in CLASS_NODE_TYPES and not enclosing_class:
            enclosing_class = current
        current = current.parent

    # If no enclosing function found, fall back to line window
    if not enclosing_function:
        return _slice_window(file_content, line_number, radius=25)

    # If the function is wrapped in an export statement or decorator definition, expand to it
    if enclosing_function.parent and enclosing_function.parent.type in ("export_statement", "decorated_definition"):
        enclosing_function = enclosing_function.parent

    func_code = _get_node_text(enclosing_function, source_bytes)

    # If inside a class, prefix the class declaration line
    if enclosing_class:
        class_text = _get_node_text(enclosing_class, source_bytes)
        class_header = class_text.splitlines()[0] if class_text.splitlines() else ""
        return f"{class_header}\n    ...\n{func_code}"

    return func_code


def extract_symbol_definition(file_path: str, file_content: str, symbol_name: str) -> str:
    """
    Searches file_content for the function or class definition matching symbol_name.
    Returns the exact source code of that symbol, or the first 50 lines as fallback.
    """
    if not file_content or not file_content.strip():
        return ""

    parser = get_parser_for_path(file_path)
    if not parser:
        return _slice_window(file_content, line_number=1, radius=50)

    source_bytes = file_content.encode("utf-8")
    try:
        tree = parser.parse(source_bytes)
    except Exception:
        return _slice_window(file_content, line_number=1, radius=50)

    # Breadth-first / depth-first search for matching identifier
    stack = [tree.root_node]
    while stack:
        node = stack.pop()
        if node.type in FUNCTION_NODE_TYPES or node.type in CLASS_NODE_TYPES:
            # Check if this node's name child matches symbol_name
            name_node = node.child_by_field_name("name")
            if name_node and _get_node_text(name_node, source_bytes) == symbol_name:
                return _get_node_text(node, source_bytes)

        stack.extend(node.children)

    # Fallback if symbol name not matched
    return _slice_window(file_content, line_number=1, radius=50)
