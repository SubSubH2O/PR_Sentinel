from src.pr_sentinel.adapters.registry import (
    ADAPTERS,
    detect_language,
    get_adapter,
    get_adapter_for_path,
    load_all_adapters,
)


def test_adapters_loaded():
    assert "python" in ADAPTERS
    assert "typescript" in ADAPTERS
    loaded = load_all_adapters()
    assert "python" in loaded
    assert "typescript" in loaded


def test_detect_python_file():
    assert detect_language("src/calc.py") == "python"
    assert detect_language("tests/test_calc.py") == "python"
    adapter = get_adapter_for_path("src/calc.py")
    assert adapter is not None
    assert adapter.language == "python"
    assert "ast_test_check" in adapter.supports


def test_detect_typescript_variants():
    assert detect_language("src/api/users.ts") == "typescript"
    assert detect_language("src/components/Button.tsx") == "typescript"
    assert detect_language("legacy.js") == "typescript"
    adapter = get_adapter_for_path("src/api/users.ts")
    assert adapter is not None
    assert "ast_test_check" in adapter.supports
    assert "async_check" in adapter.supports


def test_unknown_language_fallback():
    assert detect_language("main.go") == "unknown"
    assert detect_language("Makefile") == "unknown"
    assert detect_language("script.rb") == "unknown"
    assert get_adapter_for_path("main.go") is None
