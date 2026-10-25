import logging
from tree_sitter import Node
from src.pr_sentinel.adapters.scope import get_parser_for_path

logger = logging.getLogger("pr_sentinel.guards.null_safety")

# AST node types representing member/method/field/array access across languages
DEREF_NODE_TYPES = {
    # Java
    "method_invocation",
    "field_access",
    "array_access",
    # Python
    "attribute",
    "subscript",
    "call",
    # TypeScript / JavaScript
    "member_expression",
    "subscript_expression",
    "call_expression",
    # Go
    "selector_expression",
    "index_expression",
}


def verify_null_dereference(
    file_path: str,
    file_content: str,
    variable_name: str | None,
    dereference_line: int | None,
    diff_lines: set[int] | None,
) -> tuple[bool, str]:
    """
    Deterministic AST Guard for null-safety findings.
    
    Verifies that:
    1. A concrete dereference line was cited by the Reviewer.
    2. The dereference line exists within the PR diff (flags only what diff proves).
    3. An AST parser is available for this language (fail-closed if unsupported).
    4. An actual dereference node exists on that line whose receiver matches `variable_name`
       or is an immediate chained invocation (e.g. `func().method()`).
    5. The dereference is not enclosed in a null check (e.g. `if (v != null)`).

    NOTE (Senior Reviewer): Simple name matching can theoretically match an unrelated variable
    with the same name in a different scope. Accepted tradeoff for simplicity; track if observed.

    Returns:
        (True, "ok") if evidence proves an unguarded dereference in the diff.
        (False, reason_code) if accusation must be dropped.
    """
    # 1. Validate line existence
    if not dereference_line or dereference_line <= 0:
        logger.info(f"[NullSafetyGuard] Dropped {file_path}: no valid dereference_line provided")
        return False, "no_deref_line"

    # 2. Validate line is within PR diff
    if diff_lines is not None and dereference_line not in diff_lines:
        logger.info(
            f"[NullSafetyGuard] Dropped {file_path}:{dereference_line}: cited line is outside PR diff"
        )
        return False, "not_in_diff"

    # 3. Lookup AST parser (fail-closed for null-safety if language unsupported)
    parser = get_parser_for_path(file_path)
    if not parser:
        logger.warning(
            f"[NullSafetyGuard] Dropped {file_path}:{dereference_line}: no AST parser for language (fail-closed)"
        )
        return False, "no_ast"

    # 4. Parse source code
    source_bytes = file_content.encode("utf-8")
    tree = parser.parse(source_bytes)

    # 5. Check for syntax error nodes touching the dereference line
    has_parse_error_on_line = False

    def check_errors(node: Node):
        nonlocal has_parse_error_on_line
        if node.type == "ERROR" and (node.start_point[0] + 1 <= dereference_line <= node.end_point[0] + 1):
            has_parse_error_on_line = True
            return
        for child in node.children:
            check_errors(child)

    check_errors(tree.root_node)
    if has_parse_error_on_line:
        logger.info(
            f"[NullSafetyGuard] Dropped {file_path}:{dereference_line}: parse error touches dereference line"
        )
        return False, "parse_error"

    # 6. Locate dereference nodes on dereference_line
    matching_node = None

    def find_deref(node: Node):
        nonlocal matching_node
        # Tree-sitter start_point[0] is 0-indexed line number
        if node.start_point[0] + 1 == dereference_line:
            if node.type in DEREF_NODE_TYPES:
                # Extract receiver object child
                obj = (
                    node.child_by_field_name("object")
                    or node.child_by_field_name("array")
                    or node.child_by_field_name("operand")
                )
                if obj:
                    obj_text = source_bytes[obj.start_byte : obj.end_byte].decode(
                        "utf-8", errors="replace"
                    )
                    node_text = source_bytes[node.start_byte : node.end_byte].decode(
                        "utf-8", errors="replace"
                    )
                    # Check receiver or full subscript node matches variable name
                    if variable_name and (
                        obj_text == variable_name
                        or node_text == variable_name
                        or variable_name.startswith(obj_text)
                    ):
                        matching_node = node
                    # Check chained call directly on nullable invocation (e.g. getenv().trim())
                    elif (not variable_name or obj_text == variable_name) and obj.type in (
                        "method_invocation",
                        "call",
                        "call_expression",
                    ):
                        matching_node = node

        for child in node.children:
            find_deref(child)

    find_deref(tree.root_node)

    if not matching_node:
        logger.info(
            f"[NullSafetyGuard] Dropped {file_path}:{dereference_line}: no dereference receiver matching '{variable_name}'"
        )
        return False, "receiver_mismatch"

    # 7. Check if variable is a function/method/lambda parameter (caller input speculation)
    # A PR diff cannot prove an external caller passes null unless explicitly passed in the diff.
    if variable_name:
        is_param = False

        def check_param(n: Node):
            nonlocal is_param
            if (
                n.type in ("identifier", "name")
                and source_bytes[n.start_byte : n.end_byte].decode("utf-8", errors="replace")
                == variable_name
            ):
                curr = n.parent
                while curr:
                    if curr.type in ("parameters", "formal_parameters", "parameter_list"):
                        is_param = True
                        return
                    if curr.type in (
                        "formal_parameter",
                        "required_parameter",
                        "parameter",
                        "parameter_declaration",
                        "optional_parameter",
                    ):
                        is_param = True
                        return
                    curr = curr.parent
            for c in n.children:
                check_param(c)

        check_param(tree.root_node)
        if is_param:
            # If the property/subscript is being immediately executed as a function call (e.g. handlers[name]()),
            # do not drop it: invoking an unverified dynamic lookup can crash with TypeError if not a function.
            parent = matching_node.parent
            is_being_called = (
                parent
                and parent.type in ("call_expression", "call")
                and parent.child_by_field_name("function") == matching_node
            )
            if not is_being_called:
                logger.info(
                    f"[NullSafetyGuard] Dropped {file_path}:{dereference_line}: '{variable_name}' is a parameter; diff does not prove caller passes null"
                )
                return False, "unproven_parameter"

    # 8. Check if dereference is enclosed in an ancestor guard
    curr = matching_node.parent
    while curr:
        if curr.type in ("if_statement", "if_clause"):
            cond = curr.child_by_field_name("condition")
            if cond:
                cond_text = source_bytes[cond.start_byte : cond.end_byte].decode(
                    "utf-8", errors="replace"
                )
                # Check for explicit null checks: (v != null), (v !== null), (v is not None)
                if variable_name and variable_name in cond_text:
                    if (
                        "!= null" in cond_text
                        or "!== null" in cond_text
                        or "is not None" in cond_text
                        or "!= nil" in cond_text
                    ):
                        logger.info(
                            f"[NullSafetyGuard] Dropped {file_path}:{dereference_line}: guarded by if-condition '{cond_text}'"
                        )
                        return False, "guarded_by_check"
        curr = curr.parent

    return True, "ok"
