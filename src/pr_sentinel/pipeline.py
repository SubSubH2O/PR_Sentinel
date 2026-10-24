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
) -> BlackBoard:
    """
    Executes the Adversarial Review Pipeline across all PENDING files on the Blackboard:
    1. Layer 2: Reviewer (Prosecutor) generates accusations -> NEEDS_DEFENSE.
    2. Layer 3: Defender (Author) cross-examines with pre-injected Tree-sitter scope -> CONCEDE / REFUTE.
    3. Layer 4: Judge (Arbiter) evaluates under Silent Bias -> CONFIRMED / DROPPED.
    4. Transitions file status to HAS_FINDINGS or VERIFIED_CLEAN.
    """
    for file_rec in blackboard.pending_files:
        logger.info(f"--- Reviewing file: {file_rec.path} ---")
        # Layer 2: Reviewer
        proposed_findings = review_file_diff(
            llm_client=llm_client,
            file_path=file_rec.path,
            diff=file_rec.diff,
            full_content=file_rec.full_content,
        )
        file_rec.findings.extend(proposed_findings)

        if not proposed_findings:
            logger.info(f"🔍 [Reviewer] {file_rec.path}: Clean (0 findings proposed)")

        # Process findings needing defense
        for finding in file_rec.findings:
            if finding.final_status != "NEEDS_DEFENSE":
                continue

            logger.info(
                f"🔍 [Reviewer] Accusation on {file_rec.path}:{finding.line} "
                f"[{finding.category}/{finding.severity}]: {finding.accusation}"
            )

            # Pre-inject AST enclosing scope
            scope_snippet = get_enclosing_scope(
                file_path=file_rec.path,
                file_content=file_rec.full_content,
                line_number=finding.line,
            )
            finding.scope_snippet = scope_snippet

            # Layer 3: Defender
            defense_rec = defend_finding(
                llm_client=llm_client,
                finding=finding,
                scope_snippet=scope_snippet,
            )
            finding.defense = defense_rec
            logger.info(f"🛡️  [Defender] Response: {defense_rec.status} -> {defense_rec.rebuttal}")

            if defense_rec.status == "CONCEDED":
                finding.final_status = "CONFIRMED"
                logger.info(f"⚖️  [Adjudication] Finding {finding.id} CONFIRMED (Author conceded defect)")
            else:
                # Layer 4: Judge
                judge_rec = judge_finding(
                    llm_client=llm_client,
                    finding=finding,
                    scope_snippet=scope_snippet,
                    defense_rebuttal=defense_rec.rebuttal,
                )
                finding.judge = judge_rec

                if judge_rec.verdict == "KEEP":
                    finding.final_status = "CONFIRMED"
                    finding.actionable_fix = judge_rec.actionable_fix
                    logger.info(
                        f"⚖️  [Judge] Verdict: KEEP -> {judge_rec.reason} "
                        f"| Actionable Fix: {judge_rec.actionable_fix}"
                    )
                else:
                    finding.final_status = "DROPPED"
                    logger.info(f"⚖️  [Judge] Verdict: DROP -> {judge_rec.reason}")

        has_confirmed = any(f.final_status == "CONFIRMED" for f in file_rec.findings)
        file_rec.review_status = "HAS_FINDINGS" if has_confirmed else "VERIFIED_CLEAN"
        logger.info(f"🏁 File {file_rec.path} finalized with status: {file_rec.review_status}")

    return blackboard
