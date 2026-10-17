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
