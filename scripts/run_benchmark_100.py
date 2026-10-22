import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Optional

ROOT_DIR = Path(__file__).resolve().parent.parent

if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.pr_sentinel.llm.ollama import OllamaClient

from src.pr_sentinel.models.blackboard import PRMeta
from src.pr_sentinel.models.state import PRState
from src.pr_sentinel.phase0.runner import run_phase0
from src.pr_sentinel.phase1.orchestrator import run_orchestrator
from src.pr_sentinel.phase2.runner import run_phase2


def evaluate_benchmark(
    dataset_path: str,
    is_live: bool = False,
    output_file: str = "benchmark_100_results.txt",
    limit: Optional[int] = None,
    offset: int = 0,
):
    if not os.path.exists(dataset_path):
        print(f"Error: Dataset {dataset_path} not found.")
        sys.exit(1)

    with open(dataset_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    meta_info = data.get("meta", {})
    prs = data.get("pull_requests", [])
    if not prs and "commits" in data:
        prs = [data]
    if offset > 0:
        prs = prs[offset:]
    if limit and limit > 0:
        prs = prs[:limit]

    mode_label = "LIVE OLLAMA MODEL (qwen2.5-coder)" if is_live else "DETERMINISTIC FAST AST & RULES"
    print("=" * 80)
    print(f"🛡️  PR SENTINEL BENCHMARK EVALUATION")
    print(f"Mode: {mode_label}")
    print(f"Dataset: {dataset_path} (Evaluating {len(prs)} PRs)")
    print("=" * 80)


    dispatcher = None
    tool_callers = None
    if is_live:
        client = OllamaClient()
        tool_callers = client.get_tool_callers()

    start_time = time.time()

    total_commits = 0
    correct_verdicts = 0
    total_findings_expected = 0
    total_findings_detected = 0

    pr_results = []
    category_stats = {
        "secret": {"expected": 0, "detected": 0},
        "runtime_error": {"expected": 0, "detected": 0},
        "coverage_gap": {"expected": 0, "detected": 0},
    }

    # Confusion matrix for verdicts: approve, warn, block
    verdict_matrix = {
        "approve": {"approve": 0, "warn": 0, "block": 0},
        "warn": {"approve": 0, "warn": 0, "block": 0},
        "block": {"approve": 0, "warn": 0, "block": 0},
    }

    for pr_idx, pr in enumerate(prs, 1):
        pr_id = pr["id"]
        digits = re.sub(r"\D", "", pr_id)
        pr_id_num = int(digits) if digits else pr_idx
        title = pr.get("title", "")
        expected_findings_list = pr.get("findings", [])

        # Tally expected findings by category
        for ef in expected_findings_list:
            cat = ef.get("category")
            if cat in category_stats:
                category_stats[cat]["expected"] += 1
            total_findings_expected += 1

        pr_findings_map = {f["id"]: f for f in expected_findings_list}
        state = PRState(pr_id=pr_id_num)
        pr_commits_results = []

        commits_list = pr.get("commits", [])
        print(f"\n[{pr_idx}/{len(prs)}] Evaluating {pr_id} ({len(commits_list)} commits): {title[:45]}...", flush=True)

        for commit in commits_list:
            total_commits += 1
            commit_idx = commit.get("index", 0)
            c_sha = commit.get("sha", f"sha_{commit_idx}")
            expected = commit.get("expected", {})
            exp_verdict = expected.get("verdict", "approve")

            # ADR-021: Secret history leaks are advisory warnings (warn), not merge blockers
            active_f_objs = [pr_findings_map[fid] for fid in expected.get("active_findings", []) if fid in pr_findings_map]
            has_active_blocker = any(f.get("severity") in ("critical", "high") and f.get("rule") != "secret/history-leak" for f in active_f_objs)
            has_active_history_leak = any(f.get("rule") == "secret/history-leak" for f in active_f_objs)
            if not has_active_blocker and has_active_history_leak:
                exp_verdict = "warn"

            # Out of scope: coverage/skipped-test & coverage/test-removed (per ADR-028 & product scope call)
            has_only_out_of_scope = active_f_objs and all(f.get("rule") in ("coverage/skipped-test", "coverage/test-removed") for f in active_f_objs)
            if has_only_out_of_scope:
                exp_verdict = "approve"

            meta = PRMeta(
                pr_id=pr_id_num,
                base=pr.get("base_branch", "main"),
                head=pr.get("head_branch", "feat"),
                head_sha=c_sha,
                author=commit.get("author", "dev"),
            )

            raw_files = [
                {
                    "path": f["path"],
                    "status": f.get("status", "modified"),
                    "blob_sha": c_sha[:7],
                    "diff": f.get("patch", ""),
                }
                for f in commit.get("files", [])
            ]

            # 1. Run Phase 0
            bb, _ = run_phase0(meta, raw_files)

            # 2. Run Phase 1
            bb, is_completed = run_orchestrator(
                bb,
                dispatcher=dispatcher,
                tool_callers=tool_callers,
                state=state,
            )

            # 3. Run Phase 2
            p2_out = run_phase2(bb, is_phase1_completed=is_completed, state=state)
            state = p2_out.state

            # Map bot status to verdict (approve / warn / block)
            open_blockers = [p for p in state.posted if p.status == "open" and p.severity == "blocker"]
            open_warnings = [p for p in state.posted if p.status == "open" and p.severity == "warning"]
            has_history_leak = any(p.category == "secret_history_leak" for p in state.posted)

            if open_blockers:
                bot_verdict = "block"
            elif open_warnings or has_history_leak:
                bot_verdict = "warn"
            else:
                bot_verdict = "approve"


            # Check verdict agreement
            verdict_match = (bot_verdict == exp_verdict)
            if verdict_match:
                correct_verdicts += 1

            if exp_verdict in verdict_matrix and bot_verdict in verdict_matrix[exp_verdict]:
                verdict_matrix[exp_verdict][bot_verdict] += 1

            # Count detected findings
            for draft in bb.comment_drafts:
                total_findings_detected += 1
                cat = draft.category
                if "secret" in cat and "secret" in category_stats:
                    category_stats["secret"]["detected"] += 1
                elif ("async" in cat or "runtime" in cat) and "runtime_error" in category_stats:
                    category_stats["runtime_error"]["detected"] += 1
                elif "test" in cat and "coverage_gap" in category_stats:
                    category_stats["coverage_gap"]["detected"] += 1

            match_sym = "✔" if verdict_match else "✖"
            print(f"   {match_sym} Commit {commit_idx+1}/{len(commits_list)} [{c_sha[:7]}]: Bot={bot_verdict:<7} Exp={exp_verdict:<7} (Drafts={len(bb.comment_drafts)}, Open={len([p for p in state.posted if p.status == 'open'])})", flush=True)

            pr_commits_results.append({
                "index": commit_idx,
                "sha": c_sha,
                "expected_verdict": exp_verdict,
                "bot_verdict": bot_verdict,
                "bot_result": p2_out.result,
                "bot_status": p2_out.status_state,
                "verdict_match": verdict_match,
                "drafts_count": len(bb.comment_drafts),
                "open_issues_count": len([p for p in state.posted if p.status == "open"]),
            })

        all_commits_passed = all(c["verdict_match"] for c in pr_commits_results)
        status_symbol = "✅" if all_commits_passed else "⚠️"
        print(f"[{status_symbol}] {pr_id} Summary: {'All passed' if all_commits_passed else 'Some discrepancies'}", flush=True)


        pr_results.append({
            "id": pr_id,
            "title": title,
            "all_passed": all_commits_passed,
            "commits": pr_commits_results,
        })

    elapsed_time = time.time() - start_time
    verdict_accuracy = (correct_verdicts / total_commits) * 100 if total_commits > 0 else 0.0

    # Build scorecard text
    report_lines = [
        "",
        "=" * 80,
        "📊 PR SENTINEL 100-DATASET BENCHMARK SCORECARD",
        "=" * 80,
        f"  • Total Pull Requests:       {len(prs)}",
        f"  • Total Commits Evaluated:   {total_commits}",
        f"  • Total Execution Time:      {elapsed_time:.2f}s ({elapsed_time/total_commits:.4f}s / commit)",
        f"  • Verdict Agreement Rate:    {verdict_accuracy:.1f}% ({correct_verdicts}/{total_commits} commits)",
        "-" * 80,
        "🎯 VERDICT CONFUSION MATRIX (Expected rows -> Predicted cols):",
        f"               Approve   Warn    Block",
        f"  Approve:     {verdict_matrix['approve']['approve']:<9} {verdict_matrix['approve']['warn']:<7} {verdict_matrix['approve']['block']:<7}",
        f"  Warn:        {verdict_matrix['warn']['approve']:<9} {verdict_matrix['warn']['warn']:<7} {verdict_matrix['warn']['block']:<7}",
        f"  Block:       {verdict_matrix['block']['approve']:<9} {verdict_matrix['block']['warn']:<7} {verdict_matrix['block']['block']:<7}",
        "-" * 80,
        "🔍 FINDINGS DETECTION BREAKDOWN:",
        f"  • Total Expected Findings:   {total_findings_expected}",
        f"  • Total Detected Findings:   {total_findings_detected}",
        f"  • Secret Findings:           Exp={category_stats['secret']['expected']} | Det={category_stats['secret']['detected']}",
        f"  • Runtime Error Findings:    Exp={category_stats['runtime_error']['expected']} | Det={category_stats['runtime_error']['detected']}",
        f"  • Coverage Gap Findings:     Exp={category_stats['coverage_gap']['expected']} | Det={category_stats['coverage_gap']['detected']}",
        "=" * 80,
    ]

    report_text = "\n".join(report_lines)
    print(report_text)

    # Save to file
    with open(output_file, "w", encoding="utf-8") as f:
        f.write(report_text + "\n\n")
        f.write("DETAILED PR BREAKDOWN:\n")
        for res in pr_results:
            f.write(f"- {res['id']}: {res['title']} (Passed: {res['all_passed']})\n")
            for c in res["commits"]:
                f.write(f"    Commit {c['index']}: Exp={c['expected_verdict']} Bot={c['bot_verdict']} Match={c['verdict_match']}\n")

    # Save json summary
    json_path = output_file.replace(".txt", ".json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump({
            "total_prs": len(prs),
            "total_commits": total_commits,
            "elapsed_seconds": elapsed_time,
            "verdict_accuracy_pct": verdict_accuracy,
            "verdict_matrix": verdict_matrix,
            "category_stats": category_stats,
            "results": pr_results,
        }, f, indent=2)

    print(f"\n📁 Detailed report saved to: {output_file} & {json_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="PR Sentinel Benchmark")
    parser.add_argument("--dataset", default="tests/pr_sentinel_dataset_100.json", help="Path to 100-dataset JSON")
    parser.add_argument("--live", action="store_true", help="Run with live Ollama model")
    parser.add_argument("--limit", type=int, default=None, help="Limit number of PRs to evaluate")
    parser.add_argument("--offset", type=int, default=0, help="Offset start index of PRs to evaluate")
    parser.add_argument("--output", default="benchmark_results.txt", help="Path to output report")
    args = parser.parse_args()

    evaluate_benchmark(args.dataset, is_live=args.live, output_file=args.output, limit=args.limit, offset=args.offset)

