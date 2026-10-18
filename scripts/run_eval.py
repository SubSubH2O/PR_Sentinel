import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.pr_sentinel.llm.ollama import OllamaClient
from src.pr_sentinel.models.blackboard import PRMeta
from src.pr_sentinel.models.state import PRState
from src.pr_sentinel.phase0.runner import run_phase0
from src.pr_sentinel.phase1.orchestrator import run_orchestrator
from src.pr_sentinel.phase2.runner import run_phase2


def evaluate_single_commit(scenario: dict, dispatcher=None, tool_callers=None) -> dict:
    meta = PRMeta(
        pr_id=100,
        base="main",
        head="feat/test",
        head_sha="sha1",
        author="dev",
    )
    # Phase 0
    bb, _ = run_phase0(meta, scenario["files"])

    # Phase 1
    bb, is_completed = run_orchestrator(bb, dispatcher=dispatcher, tool_callers=tool_callers)

    # Phase 2
    output = run_phase2(bb, is_phase1_completed=is_completed)

    expected_result = scenario.get("expected_result")
    expected_issues = scenario.get("expected_issues", [])

    predicted_issues = [
        {"category": c.category, "path": c.path}
        for c in output.state.posted if c.status == "open"
    ]

    # Metrics matching
    tp = 0
    fn = 0
    fp = 0

    unmatched_expected = list(expected_issues)
    for pred in predicted_issues:
        matched = next(
            (e for e in unmatched_expected if e["category"] == pred["category"] and e["path"] == pred["path"]),
            None,
        )
        if matched:
            tp += 1
            unmatched_expected.remove(matched)
        else:
            fp += 1

    fn = len(unmatched_expected)

    result_matched = output.result == expected_result
    is_clean_test = len(expected_issues) == 0
    clean_pass = is_clean_test and output.result == "CLEAN"

    return {
        "id": scenario["id"],
        "description": scenario["description"],
        "expected_result": expected_result,
        "predicted_result": output.result,
        "result_matched": result_matched,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "is_clean_test": is_clean_test,
        "clean_pass": clean_pass,
    }


def evaluate_multi_commit(scenario: dict, dispatcher=None, tool_callers=None) -> dict:
    pr_id = 200
    state = PRState(pr_id=pr_id)
    step_results = []

    for commit_data in scenario["commits"]:
        meta = PRMeta(
            pr_id=pr_id,
            base="main",
            head="feat/multi",
            head_sha=f"sha_{commit_data['commit_index']}",
            author="dev",
        )
        # Phase 0
        bb, _ = run_phase0(meta, commit_data["files"])

        # Phase 1
        bb, is_completed = run_orchestrator(bb, dispatcher=dispatcher, tool_callers=tool_callers)

        # Phase 2 (reusing persistent state)
        output = run_phase2(bb, is_phase1_completed=is_completed, state=state)
        state = output.state

        open_count = sum(1 for p in state.posted if p.status == "open")
        resolved_count = sum(1 for p in state.posted if p.status == "resolved")
        new_count = len(output.inline_comments)

        matched = (
            output.result == commit_data["expected_result"]
            and new_count == commit_data.get("expected_new_comments", new_count)
            and open_count == commit_data.get("expected_open_count", open_count)
            and resolved_count == commit_data.get("expected_resolved_count", resolved_count)
        )

        step_results.append({
            "commit": commit_data["commit_index"],
            "expected_result": commit_data["expected_result"],
            "actual_result": output.result,
            "new_comments": new_count,
            "open_count": open_count,
            "resolved_count": resolved_count,
            "passed": matched,
        })

    all_passed = all(s["passed"] for s in step_results)
    return {
        "id": scenario["id"],
        "description": scenario["description"],
        "all_passed": all_passed,
        "steps": step_results,
    }


def main():
    dataset_path = Path("tests/fixtures/eval_scenarios.json")
    if not dataset_path.exists():
        print(f"Error: Dataset {dataset_path} not found.")
        sys.exit(1)

    with open(dataset_path) as f:
        scenarios = json.load(f)

    is_live = "--live" in sys.argv
    mode_label = "LIVE OLLAMA MODEL (qwen2.5-coder)" if is_live else "DETERMINISTIC OFFLINE"
    
    if is_live:
        client = OllamaClient()
        dispatcher = client.get_dispatcher()
        tool_callers = client.get_tool_callers()
    else:
        dispatcher = None
        tool_callers = None

    print("\n" + "=" * 80)
    print(f"🛡️  PR SENTINEL EVALUATION HARNESS [{mode_label}]")
    print("=" * 80)

    start_time = time.time()
    single_results = []
    multi_results = []

    for sc in scenarios:
        if sc.get("type") == "single_commit":
            res = evaluate_single_commit(sc, dispatcher=dispatcher, tool_callers=tool_callers)
            single_results.append(res)
            status_icon = "✅" if res["result_matched"] and res["fn"] == 0 and res["fp"] == 0 else "❌"
            print(f"[{status_icon}] {sc['id']:<35} Result: {res['predicted_result']:<8} (Exp: {res['expected_result']:<8}) TP:{res['tp']} FP:{res['fp']} FN:{res['fn']}")
        elif sc.get("type") == "multi_commit":
            res = evaluate_multi_commit(sc, dispatcher=dispatcher, tool_callers=tool_callers)
            multi_results.append(res)
            status_icon = "✅" if res["all_passed"] else "❌"
            print(f"[{status_icon}] {sc['id']:<35} (Multi-Commit Continuous Lifecycle: {'PASSED' if res['all_passed'] else 'FAILED'})")
            for step in res["steps"]:
                step_icon = "✔" if step["passed"] else "✖"
                print(f"     {step_icon} Commit {step['commit']}: Result={step['actual_result']} NewComments={step['new_comments']} Open={step['open_count']} Resolved={step['resolved_count']}")

    elapsed = time.time() - start_time

    # Calculate metrics
    total_tp = sum(r["tp"] for r in single_results)
    total_fp = sum(r["fp"] for r in single_results)
    total_fn = sum(r["fn"] for r in single_results)

    precision = (total_tp / (total_tp + total_fp)) if (total_tp + total_fp) > 0 else 1.0
    recall = (total_tp / (total_tp + total_fn)) if (total_tp + total_fn) > 0 else 1.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0

    clean_tests = [r for r in single_results if r["is_clean_test"]]
    clean_pass_rate = (sum(1 for r in clean_tests if r["clean_pass"]) / len(clean_tests)) if clean_tests else 1.0

    multi_commit_pass_rate = (sum(1 for r in multi_results if r["all_passed"]) / len(multi_results)) if multi_results else 1.0

    print("\n" + "=" * 80)
    print("📊 EVALUATION SCORECARD")
    print("=" * 80)
    print(f"  • Total Scenarios Evaluated: {len(scenarios)}")
    print(f"  • Total Execution Time:     {elapsed:.2f}s ({elapsed/len(scenarios):.3f}s / scenario)")
    print(f"  • True Positives (TP):      {total_tp}")
    print(f"  • False Positives (FP):     {total_fp}")
    print(f"  • False Negatives (FN):     {total_fn}")
    print("-" * 80)
    print(f"  🎯 Precision:                {precision * 100:.1f}%")
    print(f"  🎯 Recall:                   {recall * 100:.1f}%")
    print(f"  🎯 F1 Score:                 {f1 * 100:.1f}%")
    print(f"  🟢 Clean PR Pass Rate:       {clean_pass_rate * 100:.1f}% (Zero false alarms on clean code)")
    print(f"  🔄 Multi-Commit Dedup Rate:  {multi_commit_pass_rate * 100:.1f}% (Zero duplicate spam across pushes)")
    print("=" * 80 + "\n")


if __name__ == "__main__":
    main()
