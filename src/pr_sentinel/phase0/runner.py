from typing import Any, Tuple

from src.pr_sentinel.adapters.registry import detect_language, get_adapter
from src.pr_sentinel.adapters.tree_sitter import check_ast_logic
from src.pr_sentinel.models.blackboard import (
    BlackBoard,
    LogicFile,
    NonLogicFile,
    PRFile,
    PRMeta,
    SkippedFile,
)
from src.pr_sentinel.phase0.classifier import classify_by_rules
from src.pr_sentinel.phase0.secrets import scan_and_redact
from src.pr_sentinel.phase0.signature import extract_file_signature


def _extract_added_lines(diff: str) -> str:
    """Extract all newly added lines from a git diff for AST parsing."""
    added_lines = []
    for line in diff.splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            added_lines.append(line[1:])
    return "\n".join(added_lines)


def run_phase0(
    pr_meta: PRMeta, raw_files: list[dict[str, Any]]
) -> Tuple[BlackBoard, list[PRFile]]:
    """Execute Phase 0 deterministic preparation pipeline.

    1. Scans for secrets and redacts diffs in-place.
    2. Detects language and attaches adapter capabilities (supports).
    3. Sorts files using rules (lockfiles, deleted, docs, assets).
    4. Sorts remaining files using Tree-sitter AST (logic vs non-logic).
    5. Returns populated Blackboard and list of unresolved ambiguous files.
    """
    bb = BlackBoard(meta=pr_meta)
    ambiguous_files: list[PRFile] = []
    next_secret_id = 1

    for raw in raw_files:
        diff_text = raw.get("diff", "")
        file_path = raw["path"]

        # Step 1: Scan secrets and redact diff in-place
        candidates, redacted_diff, next_secret_id = scan_and_redact(
            diff=diff_text, path=file_path, start_id=next_secret_id
        )
        bb.secret_candidates.extend(candidates)

        # Step 2: Language detection and adapter resolution
        lang = detect_language(file_path)
        adapter = get_adapter(lang)
        supports = adapter.supports if adapter else []

        pr_file = PRFile(
            path=file_path,
            status=raw.get("status", "modified"),
            blob_sha=raw.get("blob_sha", "sha_placeholder"),
            diff=redacted_diff,
            language=lang,
        )
        bb.files.append(pr_file)

        # Pre-determine candidate change type from path conventions
        ch_type: Any = "unknown"
        if file_path.startswith("tests/") or "/tests/" in file_path or "test" in file_path.lower():
            ch_type = "test"
        elif any(file_path.endswith(ext) for ext in (".md", ".txt", ".rst")):
            ch_type = "doc"
        elif any(file_path.endswith(ext) for ext in (".json", ".yaml", ".yml", ".toml", ".lock", ".svg", ".png", ".jpg")):
            ch_type = "config"

        # Step 3: Rule classification (deleted, lockfiles, docs, assets)
        rule_result = classify_by_rules(pr_file)
        if isinstance(rule_result, SkippedFile):
            bb.skipped.append(rule_result)
            bb.signatures.append(
                extract_file_signature(
                    path=file_path,
                    status=pr_file.status,
                    diff=redacted_diff,
                    change_type=ch_type if ch_type != "unknown" else "config",
                    language=lang,
                    has_secret_candidate=bool(candidates),
                )
            )
            continue
        elif isinstance(rule_result, NonLogicFile):
            bb.non_logic_files.append(rule_result)
            bb.signatures.append(
                extract_file_signature(
                    path=file_path,
                    status=pr_file.status,
                    diff=redacted_diff,
                    change_type=ch_type if ch_type != "unknown" else "doc",
                    language=lang,
                    has_secret_candidate=bool(candidates),
                )
            )
            continue

        # Step 4: AST classification for supported code files
        added_code = _extract_added_lines(redacted_diff)

        # If there are no added lines in the diff, it's non-logic
        if not added_code.strip():
            bb.non_logic_files.append(NonLogicFile(path=file_path, by="ast"))
            bb.signatures.append(
                extract_file_signature(
                    path=file_path,
                    status=pr_file.status,
                    diff=redacted_diff,
                    change_type=ch_type if ch_type != "unknown" else "config",
                    language=lang,
                    has_secret_candidate=bool(candidates),
                )
            )
            continue

        ast_verdict = check_ast_logic(added_code, lang)
        if ast_verdict == "logic":
            ch_type = "logic"
            bb.logic_files.append(
                LogicFile(
                    path=file_path,
                    by="ast",
                    language=lang,
                    supports=supports,
                    reason="executable logic detected in diff",
                )
            )
        elif ast_verdict == "non_logic":
            if ch_type == "unknown":
                ch_type = "config"
            bb.non_logic_files.append(NonLogicFile(path=file_path, by="ast"))
        else:
            # Ambiguous: leaves it for Phase 1 AI classifier agent
            ambiguous_files.append(pr_file)

        bb.signatures.append(
            extract_file_signature(
                path=file_path,
                status=pr_file.status,
                diff=redacted_diff,
                change_type=ch_type,
                language=lang,
                has_secret_candidate=bool(candidates),
            )
        )

    return bb, ambiguous_files
