from typing import Any, Callable
from src.pr_sentinel.adapters.scope import extract_symbol_definition

MAX_EXTERNAL_FILES = 2


def read_external_symbol(
    module_path: str,
    symbol_name: str,
    file_fetcher: Callable[[str], str | None],
    session_state: dict[str, Any],
) -> dict[str, Any]:
    """
    Defender Tool: Fetches an external dependency file and extracts strictly the target symbol definition.
    Enforces a hard circuit breaker of MAX_EXTERNAL_FILES per PR review run.
    """
    fetched_files: list[str] = session_state.setdefault("external_files_fetched", [])

    # Check if this file was already fetched or if we have budget remaining
    if module_path not in fetched_files:
        if len(fetched_files) >= MAX_EXTERNAL_FILES:
            return {
                "status": "error",
                "message": f"Circuit breaker tripped: Maximum {MAX_EXTERNAL_FILES} external files allowed per PR review.",
                "file": module_path,
                "symbol": symbol_name,
            }
        fetched_files.append(module_path)

    # Fetch file content
    content = file_fetcher(module_path)
    if content is None:
        return {
            "status": "error",
            "message": f"Could not retrieve external file: {module_path}",
            "file": module_path,
            "symbol": symbol_name,
        }

    # Extract target symbol AST definition
    symbol_code = extract_symbol_definition(module_path, content, symbol_name)

    return {
        "status": "success",
        "file": module_path,
        "symbol": symbol_name,
        "code": symbol_code,
    }
