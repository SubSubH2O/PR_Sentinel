import pytest
from src.pr_sentinel.guards.null_safety import verify_null_dereference


def test_negative_ho025_assignment_only():
    """HO-025: Pure assignment to static variable with no dereference must be dropped."""
    code = """public final class Settings {
    static final int RETRIES = 4;
    static final String REGION = "eu";
    static final String SECRET_VALUE = System.getenv("SECRET_VALUE");
}"""
    valid, reason = verify_null_dereference(
        file_path="src/main/java/org/demo/catalog/Settings.java",
        file_content=code,
        variable_name="SECRET_VALUE",
        dereference_line=4,
        diff_lines={1, 2, 3, 4, 5},
    )
    assert not valid
    assert reason == "receiver_mismatch"


def test_negative_guarded_if_not_null():
    """Guarded dereference inside if (v != null) must be dropped."""
    code = """public class Handler {
    void process() {
        String v = System.getenv("SECRET_VALUE");
        if (v != null) {
            v.trim();
        }
    }
}"""
    valid, reason = verify_null_dereference(
        file_path="src/main/java/org/demo/Handler.java",
        file_content=code,
        variable_name="v",
        dereference_line=5,
        diff_lines={1, 2, 3, 4, 5, 6, 7, 8},
    )
    assert not valid
    assert reason == "guarded_by_check"


def test_positive_chained_dereference():
    """Chained method call on nullable invocation without guard must be kept."""
    code = """public class Handler {
    void process() {
        String v = System.getenv("SECRET_VALUE").trim();
    }
}"""
    valid, reason = verify_null_dereference(
        file_path="src/main/java/org/demo/Handler.java",
        file_content=code,
        variable_name=None,
        dereference_line=3,
        diff_lines={1, 2, 3, 4, 5},
    )
    assert valid
    assert reason == "ok"


def test_positive_two_line_dereference():
    """Unguarded dereference of nullable variable must be kept."""
    code = """public class Handler {
    void process() {
        String v = System.getenv("SECRET_VALUE");
        v.trim();
    }
}"""
    valid, reason = verify_null_dereference(
        file_path="src/main/java/org/demo/Handler.java",
        file_content=code,
        variable_name="v",
        dereference_line=4,
        diff_lines={1, 2, 3, 4, 5, 6},
    )
    assert valid
    assert reason == "ok"


def test_negative_dereference_not_in_diff():
    """If the dereference line is outside the PR diff, drop it (only flag what diff proves)."""
    code = """public class Handler {
    void process(String v) {
        v.trim();
    }
}"""
    valid, reason = verify_null_dereference(
        file_path="src/main/java/org/demo/Handler.java",
        file_content=code,
        variable_name="v",
        dereference_line=3,
        diff_lines={1},  # line 3 is NOT in diff
    )
    assert not valid
    assert reason == "not_in_diff"


def test_negative_no_dereference_line_provided():
    """If reviewer fails to specify a dereference line for null-safety finding, drop it."""
    code = """public class Handler {}"""
    valid, reason = verify_null_dereference(
        file_path="src/main/java/org/demo/Handler.java",
        file_content=code,
        variable_name="v",
        dereference_line=None,
        diff_lines={1},
    )
    assert not valid
    assert reason == "no_deref_line"


def test_fail_closed_on_unsupported_language():
    """If AST parser is unavailable for language, fail closed (drop finding)."""
    code = "let v = env.get('X'); v.trim();"
    valid, reason = verify_null_dereference(
        file_path="src/main/script.unknown",
        file_content=code,
        variable_name="v",
        dereference_line=1,
        diff_lines={1},
    )
    assert not valid
    assert reason == "no_ast"


def test_negative_caller_parameter_unproven_null():
    """Accessing properties on function parameters without evidence of null must be dropped."""
    code = """export function sumBy(xs, key) {
  if (!Array.isArray(xs)) throw new TypeError('xs must be array');
  return xs.reduce((a, x) => a + x[key], 0);
}"""
    valid, reason = verify_null_dereference(
        file_path="src/scheduler/helpers.js",
        file_content=code,
        variable_name="x",
        dereference_line=3,
        diff_lines={1, 2, 3, 4},
    )
    assert not valid
    assert reason == "unproven_parameter"


def test_positive_dynamic_invocation_on_parameter():
    """Immediately executing an unverified property on a parameter as a function must not be dropped."""
    code = """export function run_545(handlers, name) {
  return handlers[name]();
}"""
    valid, reason = verify_null_dereference(
        file_path="lib/webhooks/ops.js",
        file_content=code,
        variable_name="handlers",
        dereference_line=2,
        diff_lines={1, 2, 3},
    )
    assert valid
    assert reason == "ok"


