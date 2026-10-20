#!/usr/bin/env python3
"""
Trigger a real review run on a live GitHub Pull Request using the PR Sentinel v2 pipeline.

Usage:
  python3 scripts/trigger_live_review.py --repo SubSubH2O/PR_Sentinel --pr 15 --dry-run
  python3 scripts/trigger_live_review.py --repo SubSubH2O/PR_Sentinel --pr 15 --post
"""

import argparse
import logging
import os
import sys
from pathlib import Path
from dotenv import load_dotenv

# Ensure project root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.pr_sentinel.llm.ollama import OllamaClient
from src.pr_sentinel.models.blackboard import PRMeta
from src.pr_sentinel.phase0.runner import run_phase0
from src.pr_sentinel.phase1.orchestrator import run_orchestrator
from src.pr_sentinel.phase2.runner import run_phase2
from src.pr_sentinel.server.github import (
    fetch_pr_comments,
    fetch_pr_files,
    post_inline_comment,
    set_commit_status,
)
from src.pr_sentinel.server.state_recovery import reconstruct_pr_state

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("live_review")


def main():
    parser = argparse.ArgumentParser(description="Trigger PR Sentinel on a live GitHub PR")
    parser.add_argument("--repo", default="SubSubH2O/PR_Sentinel", help="Full repository name: owner/repo")
    parser.add_argument("--pr", type=int, required=True, help="Pull request number")
    parser.add_argument("--post", action="store_true", help="Actually post comments to GitHub (default is dry-run)")
    args = parser.parse_args()

    token = os.getenv("GITHUB_TOKEN")
    if not token:
        logger.error("GITHUB_TOKEN not found in environment or .env file.")
        sys.exit(1)

    owner, repo_name = args.repo.split("/", 1)
    pr_number = args.pr

    print("=" * 80)
    print(f"🛡️  PR SENTINEL LIVE NETWORK REVIEW")
    print(f"Repository: {args.repo} | PR #{pr_number}")
    print(f"Mode: {'PUBLISH TO GITHUB' if args.post else 'DRY RUN (Preview only)'}")
    print("=" * 80)

    # 1. Fetch live files and existing review comments
    print("\n[1/4] Fetching PR files and comments from GitHub API...", flush=True)
    raw_files = fetch_pr_files(owner, repo_name, pr_number, token)
    print(f"   Found {len(raw_files)} touched file(s) in PR #{pr_number}")

    existing_comments = fetch_pr_comments(owner, repo_name, pr_number, token)
    print(f"   Found {len(existing_comments)} existing review comment(s)")

    # 2. Reconstruct restart-safe state
    state = reconstruct_pr_state(pr_number, existing_comments)
    print(f"   Reconstructed PRState: {len(state.posted)} previously tracked comment(s)")

    meta = PRMeta(
        pr_id=pr_number,
        base="main",
        head="feat",
        head_sha="live_head",
        author="dev",
    )

    # 3. Phase 0 Triage
    print("\n[2/4] Running Phase 0 Deterministic Pre-AI Triage...", flush=True)
    bb, _ = run_phase0(meta, raw_files)
    print(f"   Logic files: {len(bb.logic_files)}, Secrets: {len(bb.secret_candidates)}, Skipped: {len(bb.skipped)}")

    # 4. Phase 1 Orchestrator
    print("\n[3/4] Running Phase 1 AI Orchestrator & Tool Loop...", flush=True)
    client = OllamaClient()
    dispatcher = client.get_dispatcher()
    tool_callers = client.get_tool_callers()
    bb, is_completed = run_orchestrator(bb, dispatcher=dispatcher, tool_callers=tool_callers)
    print(f"   Orchestrator completed: {is_completed}, Comment drafts generated: {len(bb.comment_drafts)}")

    # 5. Phase 2 Deduplication & Rendering
    print("\n[4/4] Running Phase 2 Deduplication & Rendering...", flush=True)
    p2_out = run_phase2(bb, is_phase1_completed=is_completed, state=state)

    print("\n" + "=" * 80)
    print("📋 PR SENTINEL REVIEW PREVIEW")
    print("=" * 80)
    print(f"Result: {p2_out.result} | Status State: {p2_out.status_state}")
    print(f"New Comments to Post: {len(p2_out.inline_comments)}")

    for i, c in enumerate(p2_out.inline_comments, 1):
        print(f"\n--- Comment {i} on {c['path']}:{c['line']} ---")
        print(c["body"])

    if p2_out.review_summary:
        print("\n--- Review Summary ---")
        print(p2_out.review_summary)

    if args.post:
        print("\n🚀 Publishing comments to GitHub...")
        for c in p2_out.inline_comments:
            res = post_inline_comment(
                owner=owner,
                repo=repo_name,
                pull_number=pr_number,
                commit_sha="HEAD",
                path=c["path"],
                line=c["line"],
                body=c["body"],
                token=token,
            )
            print(f"   Posted comment to {c['path']}:{c['line']} -> Status: {'OK' if res else 'Failed'}")
    else:
        print("\nℹ️  Dry run completed. Pass --post to publish comments to GitHub.")


if __name__ == "__main__":
    main()
