from typing import Any
from src.pr_sentinel.llm.client import LLMClient
from src.pr_sentinel.models.blackboard import FindingRecord, JudgeRecord

JUDGE_SYSTEM_PROMPT = """You are an Impartial Arbiter Judge presiding over a code review tribunal.
A Reviewer has accused code of a defect, and a Defender has submitted a rebuttal.

DECISION RUBRIC:
1. Objectively evaluate the Accusation against the Defense Rebuttal using the provided code.
2. VOTE "KEEP": The BUG is real and unhandled. You are keeping the bug finding on the final review report.
3. VOTE "DROP": The BUG is false, guarded, or doubtful. You are dropping the bug finding from the report (Silent Bias on uncertainty).
4. If you vote "KEEP", you MUST provide an exact, 1-sentence actionable fix suggestion. If "DROP", actionable_fix must be null.
5. REJECT INVALID DEFENSES: A method call or lookup does NOT guard against a crash if the code immediately chains another attribute or field access onto its return value without an explicit check or safe navigation. If an expression can return null/None and is directly dereferenced, the defect holds unless a real guard clause exists.
6. DO NOT BLINDLY TRUST CONCESSIONS: The Defender may concede out of sycophancy or ambiguity. If an Accusation relies on unproven speculation about external types or missing await without visible proof in the code snippet, vote "DROP".

SCHEMA CHAIN-OF-THOUGHT (OUTPUT FORMAT):
You must state your impartial evaluation in "reason" BEFORE deciding "verdict":
{
  "reason": "<1-2 sentence evaluation explaining whether the BUG is real (KEEP) or safe/defended (DROP)>",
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
    Layer 4: Judge (Arbiter Tribunal)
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
