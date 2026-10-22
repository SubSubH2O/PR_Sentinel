import hashlib
from typing import Callable, Optional
from pydantic import BaseModel, Field

from src.pr_sentinel.models.blackboard import BlackBoard, CommentDraft, SecretVerdict


class SecretVerifyResponse(BaseModel):
    is_real: bool
    reflection: str = Field(default="", description="Audit explanation for why this is real or dummy")


def _extract_diff_context(diff: str, target_line: int, window: int = 5) -> str:
    """Extracts a few lines around the target line in the diff for context."""
    lines = diff.splitlines()
    if not lines:
        return ""
    # Best-effort snippet extraction
    start = max(0, target_line - window)
    end = min(len(lines), target_line + window + 1)
    return "\n".join(lines[start:end])


def run_secret_verify(
    bb: BlackBoard,
    ids: list[str],
    llm_caller: Optional[Callable[[str], SecretVerifyResponse]] = None,
) -> dict:
    """
    Validates secret candidate IDs, extracts redacted context, queries LLM verifier,
    and records verdicts on the blackboard.
    """
    if not ids:
        return {"status": "error", "error": "No candidate IDs provided to verify."}

    candidate_map = {c.id: c for c in bb.secret_candidates}
    missing_ids = [cid for cid in ids if cid not in candidate_map]
    if missing_ids:
        return {
            "status": "error",
            "error": f"Unknown candidate ID(s): {', '.join(missing_ids)}. Valid IDs: {list(candidate_map.keys())}",
        }

    results = []
    file_map = {f.path: f for f in bb.files}

    for cid in ids:
        candidate = candidate_map[cid]
        pr_file = file_map.get(candidate.path)
        diff_snippet = _extract_diff_context(pr_file.diff, candidate.line) if pr_file else ""

        prompt = (
            f"Candidate: {candidate.masked} ({candidate.type})\n"
            f"File: {candidate.path}:{candidate.line}\n"
            f"Context:\n{diff_snippet}\n"
            "Is this candidate a REAL credential or a dummy / mock / documentation placeholder? "
            "If unsure, bias towards real."
        )

        target_lines = [
            line for line in diff_snippet.splitlines()
            if candidate.masked[:4] in line or "[REDACTED]" in line
        ]
        target_context = " ".join(target_lines).upper() if target_lines else diff_snippet.upper()

        has_mock_indicator = any(
            term in candidate.masked.upper() or term in target_context
            for term in ("EXAMPLE", "DUMMY", "MOCK", "FAKE", "SAMPLE", "FIXTURE", "TEST_KEY")
        )
        is_sandbox_token = "sk_test_" in diff_snippet

        # Check if file path belongs to tests or fixtures
        path_lower = candidate.path.lower()
        is_test_file = any(
            t in path_lower
            for t in ("test/", "tests/", "_test.", ".test.", "_spec.", ".spec.", "fixture", "fixtures/", "mocks/")
        )
        # Explicit live credentials should still be flagged even if placed inside a test file
        has_live_indicator = any(
            live_prefix in diff_snippet or live_prefix in candidate.masked
            for live_prefix in ("sk_live_", "AKIA")  # Real Stripe live / AWS production key prefix
        )

        # In test files, non-live synthetic tokens are treated as safe test fixtures
        is_safe_dummy = has_mock_indicator or is_sandbox_token or (is_test_file and not has_live_indicator)

        # Call verifier with fallback to 'real' if LLM fails
        if llm_caller:
            try:
                response = llm_caller(prompt)
            except Exception:
                # v2.md bias rule: unsure / error means real unless explicitly a dummy
                response = SecretVerifyResponse(
                    is_real=not is_safe_dummy,
                    reflection="LLM call failed; evaluated mock indicators",
                )
        else:
            # Deterministic default fallback: real unless explicitly safe dummy
            is_real = not is_safe_dummy
            reason = "Detected mock/dummy placeholder" if not is_real else "Potential production key"
            response = SecretVerifyResponse(is_real=is_real, reflection=reason)

        # Update or append verdict in blackboard
        existing_verdict = next((v for v in bb.secret_verdicts if v.id == cid), None)
        if existing_verdict:
            existing_verdict.is_real = response.is_real
        else:
            bb.secret_verdicts.append(SecretVerdict(id=cid, is_real=response.is_real))

        # If it is a real secret, emit a comment draft
        # Fingerprint excludes line number so it survives inter-commit line shifts
        if response.is_real:
            fp = hashlib.sha256(f"secret:{candidate.path}:{candidate.type}:{candidate.masked}".encode()).hexdigest()[:12]
            draft = CommentDraft(
                id=f"draft_secret_{cid}",
                fingerprint=fp,
                path=candidate.path,
                line=candidate.line,
                category="secret",
                severity="blocker",
                basis="secret_verified",
                issue=f"Potential leaked {candidate.type} detected.",
                evidence=f"Masked pattern '{candidate.masked}' at line {candidate.line}. Verified: {response.reflection}",
                suggestion="Revoke this secret immediately and move credentials to secure environment variables or a secret manager.",
                verdict="keep",
            )
            # Avoid duplicate drafts
            if not any(d.id == draft.id for d in bb.comment_drafts):
                bb.comment_drafts.append(draft)

        results.append({
            "id": cid,
            "is_real": response.is_real,
            "reflection": response.reflection,
        })

    return {"status": "ok", "verdicts": results}
