import logging
from typing import Callable
from src.pr_sentinel.adapters.scope import get_enclosing_scope
from src.pr_sentinel.llm.client import LLMClient
from src.pr_sentinel.models.blackboard import BlackBoard
from src.pr_sentinel.layers.layer2_reviewer import review_file_diff
from src.pr_sentinel.layers.layer3_defender import defend_finding
from src.pr_sentinel.layers.layer4_judge import judge_finding

logger = logging.getLogger("pr_sentinel.pipeline")


def run_pipeline(
    blackboard: BlackBoard,
    llm_client: LLMClient,
    file_fetcher: Callable[[str], str | None] | None = None,
    blackboard_path: str = "blackboard.json",
) -> BlackBoard:
    """
    Executes the 3-Phase Adversarial Pipeline with incremental blackboard.json checkpointing:
    Phase 1: Layer 2 Reviewer (Prosecutor) scans pending files -> generates NEEDS_DEFENSE findings.
    Phase 2: Layer 3 Defender (Author) cross-examines findings -> CONCEDED (with fix) or REFUTED.
    Phase 3: Layer 4 Judge (Arbiter) arbitrates REFUTED disputes -> KEEP (with fix) or DROP.
    """
    # =========================================================================
    # Phase 1: Reviewer (Prosecutor) across all pending files
    # =========================================================================
    for file_rec in blackboard.pending_files:
        logger.info(f"--- [Phase 1: Reviewer] Inspecting {file_rec.path} ---")
        proposed_findings = review_file_diff(
            llm_client=llm_client,
            file_path=file_rec.path,
            diff=file_rec.diff,
            full_content=file_rec.full_content,
        )
        file_rec.findings.extend(proposed_findings)

        if proposed_findings:
            file_rec.review_status = "HAS_FINDINGS"
            for f in proposed_findings:
                logger.info(f"🔍 [Reviewer] Accusation on {file_rec.path}:{f.line} [{f.category}]: {f.accusation}")
        else:
            file_rec.review_status = "VERIFIED_CLEAN"
            logger.info(f"🔍 [Reviewer] {file_rec.path}: Clean (0 findings proposed)")

        blackboard.save(blackboard_path)

    # =========================================================================
    # Phase 2: Defender (Author Advocate) across all candidate findings
    # =========================================================================
    candidate_findings = [
        (file_rec, finding)
        for file_rec in blackboard.files.values()
        for finding in file_rec.findings
        if finding.final_status == "NEEDS_DEFENSE"
    ]

    for file_rec, finding in candidate_findings:
        logger.info(f"--- [Phase 2: Defender] Evaluating finding {finding.id} on {file_rec.path}:{finding.line} ---")
        scope_snippet = get_enclosing_scope(
            file_path=file_rec.path,
            file_content=file_rec.full_content,
            line_number=finding.line,
        )
        finding.scope_snippet = scope_snippet

        defense_rec = defend_finding(
            llm_client=llm_client,
            finding=finding,
            scope_snippet=scope_snippet,
        )
        finding.defense = defense_rec
        logger.info(f"🛡️  [Defender] Response: {defense_rec.status} -> {defense_rec.rebuttal}")

        # Note (ADR-007): All candidate findings proceed to Phase 3 Judge arbitration.
        # Concessions are no longer auto-confirmed without judicial verification.

        blackboard.save(blackboard_path)

    # =========================================================================
    # Phase 3: Judge (Arbiter Tribunal) for all defended candidate findings
    # =========================================================================
    findings_to_judge = [
        (file_rec, finding)
        for file_rec in blackboard.files.values()
        for finding in file_rec.findings
        if finding.final_status == "NEEDS_DEFENSE" and finding.defense is not None
    ]

    for file_rec, finding in findings_to_judge:
        logger.info(f"--- [Phase 3: Judge] Arbitrating finding on {file_rec.path}:{finding.line} ---")
        judge_rec = judge_finding(
            llm_client=llm_client,
            finding=finding,
            scope_snippet=finding.scope_snippet,
            defense_rebuttal=f"[{finding.defense.status}] {finding.defense.rebuttal}",
        )
        finding.judge = judge_rec

        if judge_rec.verdict == "KEEP":
            finding.final_status = "CONFIRMED"
            finding.actionable_fix = (
                judge_rec.actionable_fix
                or (finding.defense.actionable_fix if finding.defense else None)
                or "Review and correct the identified defect."
            )
            logger.info(f"⚖️  [Judge] Verdict: KEEP -> {judge_rec.reason} | Fix: {finding.actionable_fix}")
        else:
            finding.final_status = "DROPPED"
            logger.info(f"⚖️  [Judge] Verdict: DROP -> {judge_rec.reason}")

        blackboard.save(blackboard_path)

    # =========================================================================
    # Finalize File Review Statuses
    # =========================================================================
    for file_rec in blackboard.files.values():
        if file_rec.review_status != "SKIPPED":
            has_confirmed = any(f.final_status == "CONFIRMED" for f in file_rec.findings)
            file_rec.review_status = "HAS_FINDINGS" if has_confirmed else "VERIFIED_CLEAN"
            logger.info(f"🏁 File {file_rec.path} finalized with status: {file_rec.review_status}")

    blackboard.save(blackboard_path)
    return blackboard
