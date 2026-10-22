from src.pr_sentinel.adapters.tree_sitter import check_ast_logic


def test_python_function_is_logic():
    code = """
def calculate_tax(amount: float) -> float:
    if amount > 100:
        return amount * 0.2
    return amount * 0.1
"""
    assert check_ast_logic(code, "python") == "logic"


def test_python_pure_comments_is_non_logic():
    code = """
# This is a documentation comment
# Explaining how the system works
"""
    assert check_ast_logic(code, "python") == "non_logic"


def test_typescript_interface_is_non_logic():
    code = """
export interface UserProfile {
    id: string;
    username: string;
    email?: string;
}

export type Status = "active" | "inactive";
"""
    assert check_ast_logic(code, "typescript") == "non_logic"


def test_typescript_function_is_logic():
    code = """
export const getUser = async (id: string) => {
    return await api.fetchUser(id);
};
"""
    assert check_ast_logic(code, "typescript") == "logic"


def test_unsupported_language_returns_ambiguous():
    assert check_ast_logic("func main() {}", "go") == "ambiguous"
    assert check_ast_logic("def hello; end", "ruby") == "ambiguous"


def test_isolated_inner_statement_without_function_header_is_logic():
    """
    Proves that when an inner line changes (e.g. function call or assignment)
    without including the outer function declaration or enclosing if/loop in the diff,
    Tree-sitter still correctly identifies it as executable logic.
    """
    # 1. Isolated Python function call / assignment from inside a method
    py_inner_line = "h = calculate_bonus(user)"
    assert check_ast_logic(py_inner_line, "python") == "logic"

    # 2. Isolated TypeScript function call from inside an if block
    ts_inner_line = "calculateFreeShipping(order);"
    assert check_ast_logic(ts_inner_line, "typescript") == "logic"

    # 3. Isolated variable mutation (e.g. h++)
    ts_mutation_line = "h++;"
    # An expression statement with update is executable logic
    assert check_ast_logic(ts_mutation_line, "typescript") == "logic"

