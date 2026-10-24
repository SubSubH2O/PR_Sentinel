from typing import Any
from src.pr_sentinel.models.blackboard import BlackBoard, PRMetadata
from src.pr_sentinel.phase0.triage import compute_diff_hash, run_layer1_triage


def reconcile_commit_update(
    previous_bb: BlackBoard | None,
    current_meta: PRMetadata,
    raw_files: list[dict[str, Any]],
) -> BlackBoard:
    """
    Multi-Commit Reconciliation & Diff-Hash Caching:
    1. If a file's diff hash matches previous commit, reuses cached review results (0 LLM calls).
    2. If a file is new or touched, runs Layer 1 triage and resets status to PENDING for fresh review.
    3. Preserves global findings (e.g. Git history leaks).
    """
    new_bb = BlackBoard(meta=current_meta)

    # Carry over global findings from previous run if present
    if previous_bb:
        new_bb.global_findings = list(previous_bb.global_findings)

    files_to_triage: list[dict[str, Any]] = []

    for file_info in raw_files:
        path = file_info.get("filename") or file_info.get("path", "")
        patch = file_info.get("patch") or file_info.get("diff", "")
        current_diff_hash = compute_diff_hash(path, patch)

        # Check for cache hit from previous run
        if previous_bb and path in previous_bb.files:
            cached_file = previous_bb.files[path]
            if cached_file.diff_hash == current_diff_hash:
                # Cache Hit: reuse existing inspection state and findings
                new_bb.files[path] = cached_file.model_copy(deep=True)
                continue

        # Cache Miss: File is new or touched in this commit
        files_to_triage.append(file_info)

    # Run Layer 1 triage only on touched/new files
    if files_to_triage:
        run_layer1_triage(new_bb, files_to_triage)

    return new_bb
