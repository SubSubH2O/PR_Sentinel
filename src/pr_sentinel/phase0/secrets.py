import json
import re
import shutil
import subprocess
from typing import Tuple

from src.pr_sentinel.models.blackboard import SecretCandidate

HUNK_HEADER = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")

# Rule name normalization for Gitleaks rule IDs
GITLEAKS_RULE_MAP = {
    "aws-access-token": "aws_key",
    "aws-access-token-loose": "aws_key",
    "github-pat": "github_token",
    "github-fine-grained-pat": "github_token",
    "stripe-api-token": "stripe_key",
    "slack-bot-token": "slack_token",
    "slack-user-token": "slack_token",
    "gcp-api-key": "google_api_key",
    "sendgrid-api-token": "sendgrid_key",
    "openai-api-key": "openai_key",
    "generic-api-key": "generic_high_entropy",
}


def mask_secret(raw: str) -> str:
    """Mask a secret showing only its prefix for safe identification."""
    return raw[:4] + "****" if len(raw) > 4 else "****"


def _scan_with_gitleaks(diff: str) -> list[dict]:
    """Runs Gitleaks over diff via pipe if gitleaks is installed."""
    if not shutil.which("gitleaks"):
        return []
    try:
        proc = subprocess.run(
            ["gitleaks", "detect", "--pipe", "--no-banner", "-f", "json", "-r", "-", "--exit-code", "0"],
            input=diff.encode("utf-8"),
            capture_output=True,
            timeout=5.0,
        )
        if proc.returncode == 0 and proc.stdout:
            data = json.loads(proc.stdout.decode("utf-8"))
            if isinstance(data, list):
                return data
    except Exception:
        pass
    return []


def scan_and_redact(
    diff: str, path: str, start_id: int = 1
) -> Tuple[list[SecretCandidate], str, int]:
    """Scan diff additions for secrets using Gitleaks and redact matches in-place."""
    # ponytail: relies entirely on gitleaks; add .gitleaks.toml if custom rules (e.g. DB URLs) needed.
    raw_secrets: set[str] = set()
    current_file_line = 0

    diff_lines = diff.splitlines()
    diff_line_info: dict[int, Tuple[int, bool, str]] = {}

    for idx, line in enumerate(diff_lines, 1):
        if line.startswith("@@"):
            match = HUNK_HEADER.match(line)
            if match:
                current_file_line = int(match.group(1))
            continue

        if line.startswith("+++") or line.startswith("---"):
            continue

        if line.startswith("+"):
            diff_line_info[idx] = (current_file_line, True, line[1:])
            current_file_line += 1
        elif line.startswith("-"):
            diff_line_info[idx] = (current_file_line, False, line[1:])
        else:
            diff_line_info[idx] = (current_file_line, False, line)
            current_file_line += 1

    raw_findings: list[Tuple[int, str, str]] = []
    seen_findings: set[Tuple[int, str]] = set()
    for finding in _scan_with_gitleaks(diff):
        diff_line_num = finding.get("StartLine", 0)
        token = str(finding.get("Secret") or finding.get("Match") or "").strip('"\'')
        if not token:
            continue

        info = diff_line_info.get(diff_line_num)
        if info and info[1]:
            file_line = max(1, info[0])
            finding_key = (file_line, token)
            if finding_key in seen_findings:
                continue
            seen_findings.add(finding_key)

            rule_id = str(finding.get("RuleID") or "secret")
            normalized_type: str = GITLEAKS_RULE_MAP.get(rule_id) or rule_id.replace("-", "_")
            if token.startswith("sk-") and not token.startswith("sk_live_") and not token.startswith("sk_test_"):
                normalized_type = "openai_key"

            raw_secrets.add(token)
            raw_findings.append((file_line, normalized_type, token))

    # Sort by line and instantiate candidates with final IDs in one pass
    raw_findings.sort(key=lambda f: f[0])
    candidates = [
        SecretCandidate(
            id=f"s{idx}",
            path=path,
            line=line,
            type=sec_type,
            masked=mask_secret(token),
        )
        for idx, (line, sec_type, token) in enumerate(raw_findings, start_id)
    ]

    redacted_diff = diff
    for secret in sorted((s for s in raw_secrets if s), key=len, reverse=True):
        redacted_diff = redacted_diff.replace(secret, "[REDACTED]")

    return candidates, redacted_diff, start_id + len(candidates)
