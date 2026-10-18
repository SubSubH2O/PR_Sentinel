import re
from typing import Tuple

from src.pr_sentinel.models.blackboard import SecretCandidate

HUNK_HEADER = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")

PATTERNS = {
    "aws_key": re.compile(r"\b(AKIA[0-9A-Z]{16})\b"),
    "github_token": re.compile(r"\b(gh[pousr]_[A-Za-z0-9_]{36,255})\b"),
    "openai_key": re.compile(r"\b(sk-[A-Za-z0-9_-]{20,})\b"),
    "stripe_key": re.compile(r"\b(sk_(?:live|test)_[0-9a-zA-Z]{24,})\b"),
    "slack_token": re.compile(r"\b(xox[baprs]-[0-9]{10,13}-[0-9]{10,13}[a-zA-Z0-9-]*)\b"),
    "private_key": re.compile(r"-----BEGIN [A-Z ]+ PRIVATE KEY-----"),
}


def mask_secret(raw: str) -> str:
    """Mask a secret showing only its prefix for safe identification."""
    if len(raw) > 4:
        return raw[:4] + "****"
    return raw[:2] + "****"


def scan_and_redact(
    diff: str, path: str, start_id: int = 1
) -> Tuple[list[SecretCandidate], str, int]:
    """Scan diff additions for secrets and return candidates, redacted diff, and next ID.

    Tracks the new file line counter using git diff hunk headers. Only added lines
    (starting with '+') are scanned for leaks.
    """
    candidates: list[SecretCandidate] = []
    raw_secrets: set[str] = set()
    current_id = start_id
    current_file_line = 0

    lines = diff.splitlines()

    for line in lines:
        if line.startswith("@@"):
            match = HUNK_HEADER.match(line)
            if match:
                current_file_line = int(match.group(1))
            continue

        if line.startswith("+++") or line.startswith("---"):
            continue

        if line.startswith("+"):
            content = line[1:]
            for secret_type, regex in PATTERNS.items():
                for match in regex.finditer(content):
                    raw_token = match.group(0)
                    raw_secrets.add(raw_token)
                    candidates.append(
                        SecretCandidate(
                            id=f"s{current_id}",
                            path=path,
                            line=current_file_line,
                            type=secret_type,
                            masked=mask_secret(raw_token),
                        )
                    )
                    current_id += 1
            current_file_line += 1
        elif line.startswith("-"):
            # Deleted lines belong to old file; do not increment new line counter
            continue
        else:
            # Context line
            current_file_line += 1

    # Redact all detected raw secrets in-place
    redacted_diff = diff
    for secret in raw_secrets:
        redacted_diff = redacted_diff.replace(secret, "[REDACTED]")

    return candidates, redacted_diff, current_id