import hashlib
import json
import os
import shutil
import subprocess
from typing import Any

from src.pr_sentinel.models.blackboard import BlackBoard, FileRecord, FindingRecord


# File Skip Rules
DOC_EXTENSIONS = {".md", ".markdown", ".txt", ".rst", ".adoc"}
DOC_PATHS = {"docs/", "documentation/", "licenses/", "license"}

LOCKFILE_NAMES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "pipfile.lock",
    "cargo.lock",
    "composer.lock",
    "go.sum",
    "gemfile.lock",
}

ASSET_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    ".ico",
    ".webp",
    ".mp4",
    ".mp3",
    ".pdf",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
}

BUILD_OR_VENDORED_PARTS = {
    "/dist/",
    "/build/",
    "/vendor/",
    "/node_modules/",
    "/coverage/",
    "/.next/",
    "/out/",
}


def should_skip_file(path: str) -> tuple[bool, str]:
    """
    Deterministically determines if a file path should be skipped from review.
    Returns (True, reason) if skipped, else (False, "").
    """
    clean_path = path.strip().replace("\\", "/")
    lower_path = clean_path.lower()
    filename = os.path.basename(lower_path)
    _, ext = os.path.splitext(lower_path)

    # 1. Lockfiles
    if filename in LOCKFILE_NAMES:
        return True, "lockfile"

    # 2. Documentation
    if ext in DOC_EXTENSIONS or any(lower_path.startswith(dp) for dp in DOC_PATHS) or filename in DOC_PATHS:
        return True, "documentation"

    # 3. Static Assets & Media
    if ext in ASSET_EXTENSIONS:
        return True, "asset"

    # 4. Build or Minified Artifacts
    if filename.endswith(".min.js") or filename.endswith(".min.css") or any(b in ("/" + lower_path) for b in BUILD_OR_VENDORED_PARTS):
        return True, "build_or_vendored"

    return False, ""


def compute_diff_hash(path: str, diff: str) -> str:
    """Computes a SHA-256 fingerprint for a file diff."""
    content = f"{path}\n{diff}".encode("utf-8")
    return hashlib.sha256(content).hexdigest()


def redact_secrets_in_text(text: str, raw_secrets: list[str]) -> str:
    """
    Safely replaces raw secrets with [REDACTED] in memory.
    Sorts descending by length to avoid partial substring redactions.
    """
    if not text or not raw_secrets:
        return text

    sorted_secrets = sorted({s for s in raw_secrets if s.strip()}, key=len, reverse=True)
    redacted = text
    for secret in sorted_secrets:
        redacted = redacted.replace(secret, "[REDACTED]")
    return redacted


def scan_secrets_with_gitleaks(diff_text: str) -> list[dict[str, Any]]:
    """
    Scans a unified diff via Gitleaks CLI pipe mode.
    Returns structured secret findings, or an empty list if clean or unavailable.
    """
    if not diff_text or not diff_text.strip():
        return []

    gitleaks_bin = shutil.which("gitleaks") or "/opt/homebrew/bin/gitleaks"
    if not os.path.exists(gitleaks_bin) and not shutil.which("gitleaks"):
        return []

    cmd = [gitleaks_bin, "detect", "--pipe", "-f", "json", "-r", "-"]

    try:
        proc = subprocess.run(
            cmd,
            input=diff_text,
            capture_output=True,
            text=True,
            timeout=10,
        )
        # Gitleaks returns 1 when leaks are found, 0 when clean
        if proc.returncode in (0, 1) and proc.stdout.strip():
            try:
                results = json.loads(proc.stdout)
                return results if isinstance(results, list) else []
            except json.JSONDecodeError:
                return []
        return []
    except (subprocess.TimeoutExpired, Exception):
        return []


def run_layer1_triage(blackboard: BlackBoard, raw_files: list[dict[str, Any]]) -> BlackBoard:
    """
    Layer 1 Deterministic Triage:
    1. Populates blackboard.files with FileRecord.
    2. Identifies skipped files (docs, lockfiles, assets).
    3. Scans non-skipped diff additions with Gitleaks.
    4. Fast-paths detected secrets directly to CONFIRMED blockers and redacts diffs.
    """
    for file_info in raw_files:
        path = file_info.get("filename") or file_info.get("path", "")
        status = file_info.get("status", "modified")
        patch = file_info.get("patch") or file_info.get("diff", "")
        content = file_info.get("content") or file_info.get("full_content", "")

        is_skipped, skip_reason = should_skip_file(path)
        diff_hash = compute_diff_hash(path, patch)

        file_rec = FileRecord(
            path=path,
            status=status if status in ("added", "modified", "deleted") else "modified",
            diff_hash=diff_hash,
            diff=patch,
            full_content=content,
            review_status="SKIPPED" if is_skipped else "PENDING",
            skip_reason=skip_reason,
            findings=[],
        )

        # Non-skipped files undergo deterministic secret scanning
        if not is_skipped and patch:
            secret_matches = scan_secrets_with_gitleaks(patch)
            raw_secrets_to_redact = []

            for i, match in enumerate(secret_matches):
                secret_token = match.get("Secret", "")
                rule_id = match.get("RuleID", "generic-secret")
                line_no = match.get("StartLine", 1)

                if secret_token:
                    raw_secrets_to_redact.append(secret_token)

                finding = FindingRecord(
                    id=f"sec_{diff_hash[:8]}_{i+1}",
                    file=path,
                    line=max(1, line_no),
                    category="secret",
                    severity="blocker",
                    source_layer="layer1_deterministic",
                    accusation=f"Exposed credential detected ({rule_id})",
                    final_status="CONFIRMED",
                )
                file_rec.findings.append(finding)

            if raw_secrets_to_redact:
                file_rec.diff = redact_secrets_in_text(file_rec.diff, raw_secrets_to_redact)
                file_rec.full_content = redact_secrets_in_text(file_rec.full_content, raw_secrets_to_redact)
                file_rec.review_status = "HAS_FINDINGS"

        blackboard.files[path] = file_rec

    return blackboard
