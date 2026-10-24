import argparse
import json
import logging
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.pr_sentinel.llm.client import LLMClient
from src.pr_sentinel.models.blackboard import BlackBoard, PRMetadata
from src.pr_sentinel.gate.completion_gate import evaluate_completion_gate
from src.pr_sentinel.pipeline import run_pipeline
from src.pr_sentinel.layers.layer5_delivery import reconcile_commit_update, compute_verdict


def setup_eval_logging(log_file: str, verbose: bool = False):
    """Sets up file and optional console logging for the evaluation run."""
    logger = logging.getLogger("pr_sentinel")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    formatter = logging.Formatter("[%(asctime)s] [%(levelname)s] %(message)s", datefmt="%H:%M:%S")

    # File Handler
    fh = logging.FileHandler(log_file, mode="w")
    fh.setLevel(logging.INFO)
    fh.setFormatter(formatter)
    logger.addHandler(fh)

    # Console Handler if verbose
    if verbose:
        ch = logging.StreamHandler(sys.stdout)
        ch.setLevel(logging.INFO)
        ch.setFormatter(formatter)
        logger.addHandler(ch)


def run_benchmark(
    dataset_path: str,
    limit: int = 5,
    model_name: str | None = None,
    log_file: str = "eval_run.log",
    verbose: bool = False,
    exclude_tags: str | None = None,
):
    setup_eval_logging(log_file=log_file, verbose=verbose)

    if not os.path.exists(dataset_path):
        print(f"Dataset not found: {dataset_path}")
        sys.exit(1)

    with open(dataset_path, "r") as f:
        data = json.load(f)

    raw_prs = data.get("pull_requests", [])
    if exclude_tags:
        excluded_set = {t.strip() for t in exclude_tags.split(",") if t.strip()}
        filtered_prs = [
            pr for pr in raw_prs
            if not any(tag in excluded_set for tag in pr.get("tags", []))
        ]
        pull_requests = filtered_prs[:limit]
        print(f"Filtering active: excluding tags {excluded_set} ({len(filtered_prs)} PRs match)")
    else:
        pull_requests = raw_prs[:limit]

    total_prs = len(pull_requests)
    print(f"\n🚀 Running PR Sentinel v3 Benchmark Evaluation on {total_prs} PR(s)")
    print(f"Dataset: {dataset_path}")
    print(f"Log File: {os.path.abspath(log_file)}")

    llm_client = LLMClient(model=model_name)
    print(f"Inference Model: {llm_client.model} @ {llm_client.base_url}\n")

    total_commits = 0
    correct_binary = 0

    clean_total = 0
    clean_approved = 0
    clean_flagged = 0

    flawed_total = 0
    flawed_caught = 0
    flawed_missed = 0

    start_time = time.time()

    for pr_idx, pr in enumerate(pull_requests, start=1):
        pr_id = pr.get("id", f"PR-{pr_idx}")
        title = pr.get("title", "")
        print(f"\n=======================================================")
        print(f"[{pr_idx}/{total_prs}] {pr_id}: {title}")
        print(f"=======================================================")

        bb: BlackBoard | None = None
        pr_content_map = {
            (f.get("path") or f.get("filename", "")): f.get("content_after", "")
            for f in pr.get("files", [])
        }

        for commit_idx, commit in enumerate(pr.get("commits", []), start=1):
            total_commits += 1
            commit_sha = commit.get("sha", f"sha_{commit_idx}")
            expected = commit.get("expected", {})
            raw_exp_verdict = expected.get("verdict", "approve")
            expected_binary = "clean" if raw_exp_verdict == "approve" else "warning"

            c_start = time.time()
            current_meta = PRMetadata(pr_id=pr_idx, commit_sha=commit_sha)

            # 1. Reconcile / Layer 1 Triage
            raw_files = commit.get("files", [])
            for rf in raw_files:
                rf_path = rf.get("path") or rf.get("filename", "")
                if rf_path in pr_content_map and "content_after" not in rf:
                    rf["content_after"] = pr_content_map[rf_path]

            bb = reconcile_commit_update(previous_bb=bb, current_meta=current_meta, raw_files=raw_files)

            # 2. Adversarial Pipeline (Layers 2 - 4)
            bb = run_pipeline(bb, llm_client=llm_client)

            # 3. Completion Gate
            gate_passed, violations = evaluate_completion_gate(bb)
            if not gate_passed:
                print(f"  ❌ Gate Violations on {commit_sha[:7]}: {violations}")

            # 4. Binary Verdict
            bot_verdict = compute_verdict(bb)
            c_duration = time.time() - c_start

            is_match = bot_verdict == expected_binary
            if is_match:
                correct_binary += 1

            if expected_binary == "clean":
                clean_total += 1
                if bot_verdict == "clean":
                    clean_approved += 1
                else:
                    clean_flagged += 1
            else:
                flawed_total += 1
                if bot_verdict == "warning":
                    flawed_caught += 1
                else:
                    flawed_missed += 1

            icon = "✅" if is_match else "❌"
            confirmed_count = len(bb.confirmed_findings)
            print(
                f"  {icon} Commit {commit_idx} ({commit_sha[:7]}): "
                f"Expected={expected_binary.upper()} ({raw_exp_verdict}) | "
                f"Bot={bot_verdict.upper()} ({confirmed_count} issues) | "
                f"Time={c_duration:.2f}s"
            )

    total_duration = time.time() - start_time
    avg_latency = total_duration / max(1, total_commits)
    acc = (correct_binary / max(1, total_commits)) * 100

    print(f"\n=======================================================")
    print(f"📊 BENCHMARK EVALUATION SUMMARY")
    print(f"=======================================================")
    print(f"PRs Evaluated:            {total_prs}")
    print(f"Commits Evaluated:        {total_commits}")
    print(f"Total Execution Time:     {total_duration:.1f}s")
    print(f"Average Latency / Commit: {avg_latency:.2f}s")
    print(f"Binary Verdict Accuracy:  {acc:.1f}% ({correct_binary}/{total_commits})")
    print(f"\nBreakdown:")
    print(f"  Clean Commits (Expected Clean):   {clean_approved}/{clean_total} approved ({clean_flagged} false alarms)")
    print(f"  Flawed Commits (Expected Issues): {flawed_caught}/{flawed_total} caught ({flawed_missed} missed)")
    print(f"=======================================================\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Evaluate PR Sentinel v3 against golden benchmark")
    parser.add_argument("--dataset", default="tests/pr_sentinel_holdout_100.json", help="Path to JSON dataset")
    parser.add_argument("--limit", type=int, default=5, help="Number of PRs to evaluate")
    parser.add_argument("--model", default=None, help="LLM model name override")
    parser.add_argument("--log-file", default="eval_run.log", help="Path to write detailed agent logs")
    parser.add_argument("--verbose", action="store_true", help="Also stream agent dialogue to stdout")
    parser.add_argument(
        "--exclude-tags",
        default="coverage",
        help="Comma-separated tags to exclude (e.g. 'coverage' since CI handles missing tests)",
    )
    args = parser.parse_args()

    run_benchmark(
        dataset_path=args.dataset,
        limit=args.limit,
        model_name=args.model,
        log_file=args.log_file,
        verbose=args.verbose,
        exclude_tags=args.exclude_tags,
    )
