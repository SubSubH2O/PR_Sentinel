#!/usr/bin/env python3
import json
import subprocess
import sys
import time
from pathlib import Path

# Ensure project root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.pr_sentinel.llm.ollama import OllamaClient
from src.pr_sentinel.models.blackboard import PRMeta
from src.pr_sentinel.phase0.runner import run_phase0
from src.pr_sentinel.phase1.orchestrator import run_orchestrator
from src.pr_sentinel.phase2.runner import run_phase2


def get_git_diff_files(base_ref: str = "origin/main", head_ref: str = "HEAD") -> list[dict]:
    # List files changed
    status_out = subprocess.check_output(
        ["git", "diff", "--name-status", f"{base_ref}...{head_ref}"],
        text=True,
    )
    raw_files = []
    for line in status_out.strip().splitlines():
        if not line:
            continue
        parts = line.split("\t")
        status_char = parts[0][0]
        file_path = parts[-1]

        status_map = {"A": "added", "M": "modified", "D": "deleted", "R": "renamed"}
        status = status_map.get(status_char, "modified")

        # Get diff for this specific file
        file_diff = subprocess.check_output(
            ["git", "diff", f"{base_ref}...{head_ref}", "--", file_path],
            text=True,
        )

        raw_files.append({
            "path": file_path,
            "status": status,
            "blob_sha": "head_blob",
            "diff": file_diff,
        })
    return raw_files


def main():
    print("=" * 80)
    print("🛡️  PR #16 BENCHMARK: STRATEGIC PLANNER & BATCH EXECUTOR")
    print("=" * 80)

    raw_files = get_git_diff_files()
    print(f"Loaded {len(raw_files)} files from git diff (origin/main...HEAD).")

    meta = PRMeta(
        pr_id=16,
        base="main",
        head="feat/v2-full-architecture",
        head_sha="head16",
        author="sjw",
    )

    t0 = time.time()

    # 1. Phase 0 Triage
    print("\n[Stage 1] Running Phase 0 Intake & Signature Extraction...")
    bb, _ = run_phase0(meta, raw_files)
    print(f"   Files: {len(bb.files)}")
    print(f"   Logic files: {len(bb.logic_files)}")
    print(f"   Non-logic files: {len(bb.non_logic_files)}")
    print(f"   Skipped files: {len(bb.skipped)}")
    print(f"   Secret candidates: {len(bb.secret_candidates)}")
    print(f"   File signatures generated: {len(bb.signatures)}")

    # 2. Phase 1 Strategic Orchestrator with Live Ollama
    print("\n[Stage 2] Running Phase 1 Strategic Review Pipeline with live Ollama...")
    client = OllamaClient()
    tool_callers = client.get_tool_callers()

    bb, is_completed = run_orchestrator(bb, tool_callers=tool_callers)
    p1_time = time.time() - t0

    print(f"\n[Stage 3] Phase 1 Completed: {is_completed} in {p1_time:.2f}s")
    print(f"   Runtime check results recorded: {len(bb.runtime_checks)}")
    print(f"   Comment drafts generated: {len(bb.comment_drafts)}")

    # 3. Phase 2 Deduplication & Reporting
    p2_out = run_phase2(bb, is_phase1_completed=is_completed)
    total_time = time.time() - t0

    print("\n" + "=" * 80)
    print("📋 PR #16 REVIEW SUMMARY TABLE")
    print("=" * 80)
    if p2_out.review_summary:
        print(p2_out.review_summary)
    else:
        print(f"Result: {p2_out.result} (No comments emitted)")

    print("\n" + "=" * 80)
    print("📊 BENCHMARK METRICS SUMMARY")
    print("=" * 80)
    print(f"Total Files Analyzed: {len(raw_files)}")
    print(f"Completion Gate Passed: {is_completed}")
    print(f"Total Latency: {total_time:.2f}s (Phase 1: {p1_time:.2f}s)")
    print(f"Total Findings Published: {len(p2_out.inline_comments)}")
    print("=" * 80)


if __name__ == "__main__":
    main()
