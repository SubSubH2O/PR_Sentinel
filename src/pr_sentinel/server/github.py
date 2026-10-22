import logging
from typing import Any, Optional
import httpx

logger = logging.getLogger("pr_sentinel.server.github")
GITHUB_API_BASE = "https://api.github.com"


def _headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github.v3+json",
        "User-Agent": "PR-Sentinel/0.2.0",
    }


def fetch_pr_files(owner: str, repo: str, pull_number: int, token: str) -> list[dict[str, Any]]:
    """Fetches touched files and their unified diff patches for a pull request."""
    url = f"{GITHUB_API_BASE}/repos/{owner}/{repo}/pulls/{pull_number}/files"
    with httpx.Client(headers=_headers(token), timeout=20.0) as client:
        resp = client.get(url)
        resp.raise_for_status()
        raw_list = resp.json()

    # Convert to PR Sentinel raw_files blackboard format
    out = []
    for f in raw_list:
        out.append({
            "path": f.get("filename", ""),
            "status": f.get("status", "modified"),
            "blob_sha": f.get("sha", "")[:7],
            "diff": f.get("patch", ""),
        })
    return out


def fetch_pr_comments(owner: str, repo: str, pull_number: int, token: str) -> list[dict[str, Any]]:
    """Fetches all existing review comments on a pull request for state reconstruction."""
    url = f"{GITHUB_API_BASE}/repos/{owner}/{repo}/pulls/{pull_number}/comments"
    with httpx.Client(headers=_headers(token), timeout=20.0) as client:
        resp = client.get(url)
        resp.raise_for_status()
        return resp.json()


def post_inline_comment(
    owner: str,
    repo: str,
    pull_number: int,
    commit_sha: str,
    path: str,
    line: int,
    body: str,
    token: str,
) -> Optional[dict[str, Any]]:
    """Posts an inline review comment on a specific file and line."""
    url = f"{GITHUB_API_BASE}/repos/{owner}/{repo}/pulls/{pull_number}/comments"
    payload = {
        "body": body,
        "commit_id": commit_sha,
        "path": path,
        "line": line,
    }
    try:
        with httpx.Client(headers=_headers(token), timeout=20.0) as client:
            resp = client.post(url, json=payload)
            resp.raise_for_status()
            return resp.json()
    except Exception as e:
        logger.error("Failed to post inline comment to %s/%s PR #%s: %s", owner, repo, pull_number, e)
        return None


def post_pr_summary_comment(
    owner: str,
    repo: str,
    pull_number: int,
    body: str,
    token: str,
) -> Optional[dict[str, Any]]:
    """Posts a top-level review summary comment in the PR conversation tab."""
    url = f"{GITHUB_API_BASE}/repos/{owner}/{repo}/issues/{pull_number}/comments"
    payload = {"body": body}
    try:
        with httpx.Client(headers=_headers(token), timeout=20.0) as client:
            resp = client.post(url, json=payload)
            resp.raise_for_status()
            return resp.json()
    except Exception as e:
        logger.error("Failed to post summary comment to %s/%s PR #%s: %s", owner, repo, pull_number, e)
        return None


def set_commit_status(
    owner: str,
    repo: str,
    sha: str,
    state: str,
    description: str,
    token: str,
    context: str = "pr-sentinel/review",
) -> Optional[dict[str, Any]]:
    """Sets the commit status on GitHub (ADR-022: Pure Advisory Model always uses state='success')."""
    url = f"{GITHUB_API_BASE}/repos/{owner}/{repo}/statuses/{sha}"
    payload = {
        "state": state,
        "description": description[:140],
        "context": context,
    }
    try:
        with httpx.Client(headers=_headers(token), timeout=20.0) as client:
            resp = client.post(url, json=payload)
            resp.raise_for_status()
            return resp.json()
    except Exception as e:
        logger.error("Failed to set commit status on %s/%s at %s: %s", owner, repo, sha, e)
        return None
