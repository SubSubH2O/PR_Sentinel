from src.pr_sentinel.adapters.scope import (
    get_enclosing_scope,
    extract_symbol_definition,
)
from src.pr_sentinel.phase1.tools.external_symbol import read_external_symbol


def test_python_standalone_function_scope():
    """Verify enclosing function extraction in Python."""
    code = """# top comment
def calculate_tax(amount: float) -> float:
    rate = 0.15
    return amount * rate

def another_func():
    pass
"""
    # Line 3 is inside calculate_tax
    scope = get_enclosing_scope("tax.py", code, line_number=3)
    assert "def calculate_tax(amount: float) -> float:" in scope
    assert "return amount * rate" in scope
    assert "another_func" not in scope


def test_python_class_method_with_class_header():
    """Verify class method extraction prefixes class declaration line."""
    code = """class PaymentService:
    @authenticate
    def process_charge(self, user_id: str, amount: int):
        if amount <= 0:
            raise ValueError("Invalid amount")
        return stripe.charge(user_id, amount)

    def refund(self):
        pass
"""
    # Line 5 is inside process_charge
    scope = get_enclosing_scope("services/payment.py", code, line_number=5)
    assert "class PaymentService:" in scope
    assert "def process_charge(self, user_id: str, amount: int):" in scope
    assert "return stripe.charge(user_id, amount)" in scope
    assert "def refund" not in scope


def test_typescript_function_scope():
    """Verify enclosing function extraction in TypeScript."""
    code = """export function verifyAuth(token: string): boolean {
    if (!token) {
        return false;
    }
    return jwt.verify(token);
}
"""
    scope = get_enclosing_scope("src/auth.ts", code, line_number=4)
    assert "export function verifyAuth(token: string): boolean" in scope
    assert "return jwt.verify(token);" in scope


def test_go_and_rust_function_scopes():
    """Verify Go and Rust function scope extraction."""
    go_code = """package main

func HandleRequest(w http.ResponseWriter, r *http.Request) {
    w.WriteHeader(200)
}
"""
    go_scope = get_enclosing_scope("server.go", go_code, line_number=4)
    assert "func HandleRequest" in go_scope

    rust_code = """pub fn compute_hash(input: &str) -> String {
    let mut hasher = Sha256::new();
    hasher.finalize()
}
"""
    rust_scope = get_enclosing_scope("src/lib.rs", rust_code, line_number=2)
    assert "pub fn compute_hash" in rust_scope


def test_top_level_fallback_window():
    """Verify fallback to line window when code is outside of functions."""
    code = "\n".join([f"line_{i} = {i}" for i in range(1, 100)])
    scope = get_enclosing_scope("config.py", code, line_number=50)

    assert "line_50 = 50" in scope
    assert "line_25 = 25" in scope
    assert "line_75 = 75" in scope
    assert "line_1 = 1" not in scope  # Beyond 25 lines


def test_extract_symbol_definition():
    """Verify target symbol definition extraction from a file."""
    code = """def helper():
    return 1

def target_symbol(user):
    return user.is_active

class OtherClass:
    pass
"""
    snippet = extract_symbol_definition("utils.py", code, "target_symbol")
    assert "def target_symbol(user):" in snippet
    assert "return user.is_active" in snippet
    assert "OtherClass" not in snippet


def test_read_external_symbol_circuit_breaker():
    """Verify circuit breaker stops tool calls after 2 external files."""
    state = {}
    mock_files = {
        "auth/service.py": "def verify_token(token):\n    return token != ''\n",
        "db/client.py": "def get_db():\n    return None\n",
        "metrics/stats.py": "def record_metric():\n    pass\n",
    }
    fetcher = lambda path: mock_files.get(path)

    # 1. Fetch file 1 -> Success
    res1 = read_external_symbol("auth/service.py", "verify_token", fetcher, state)
    assert res1["status"] == "success"
    assert "verify_token" in res1["code"]

    # 2. Fetch file 2 -> Success
    res2 = read_external_symbol("db/client.py", "get_db", fetcher, state)
    assert res2["status"] == "success"

    # 3. Fetch file 3 -> Tripped Circuit Breaker
    res3 = read_external_symbol("metrics/stats.py", "record_metric", fetcher, state)
    assert res3["status"] == "error"
    assert "Circuit breaker tripped" in res3["message"]
