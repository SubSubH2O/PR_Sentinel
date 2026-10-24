from typing import Any
from src.pr_sentinel.llm.client import LLMClient
from src.pr_sentinel.models.blackboard import FindingRecord, JudgeRecord

JUDGE_SYSTEM_PROMPT = """You are an Impartial Arbiter Judge presiding over a code review tribunal.
A Reviewer has accused code of a defect, and a Defender has submitted a rebuttal.

DECISION RUBRIC:
1. Objectively evaluate the Accusation against the Defense Rebuttal using the provided code.
2. SILENT BIAS ON UNCERTAINTY (CRITICAL): If you are not >= 80% certain that the bug is real and unhandled in production, you MUST vote "DROP". Better to dismiss a subtle theoretical nit than to nag a developer with a false positive.
3. Vote "KEEP" only if the defect is demonstrably real and the defense failed to prove protection.
4. If you vote "KEEP", you MUST provide an exact, 1-sentence actionable fix suggestion. If "DROP", actionable_fix must be null.

SCHEMA CHAIN-OF-THOUGHT (OUTPUT FORMAT):
You must state your impartial evaluation in "reason" BEFORE deciding "verdict":
{
  "reason": "<1-2 sentence evaluation explaining why the defense won or failed>",
  "verdict": "KEEP" | "DROP",
  "actionable_fix": "<1-sentence concrete fix recommendation if KEEP, else null>"
}
"""


def judge_finding(
    llm_client: LLMClient,
    finding: FindingRecord,
    scope_snippet: str,
    defense_rebuttal: str,
) -> JudgeRecord:
    """
    Layer 4 Judge (Arbiter Tribunal):
    Impartially evaluates accusation vs. rebuttal under Silent Bias. Returns JudgeRecord.
    """
    user_prompt = f"""File: {finding.file}
Line: {finding.line}
Accusation: {finding.accusation}

Code:
```
{scope_snippet}
```

Defender's Rebuttal:
"{defense_rebuttal}"

Evaluate the arguments and render your verdict.
"""
    messages = [
        {"role": "system", "content": JUDGE_SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]

    response = llm_client.chat_json(messages)

    verdict_str = response.get("verdict", "DROP").upper()
    verdict = "KEEP" if verdict_str == "KEEP" else "DROP"
    reason = response.get("reason") or "Judicial evaluation concluded."
    actionable_fix = response.get("actionable_fix") if verdict == "KEEP" else None

    return JudgeRecord(
        verdict=verdict,
        reason=reason,
        actionable_fix=actionable_fix,
    )
