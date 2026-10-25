import base64
import logging
from typing import Any
import httpx

logger = logging.getLogger("pr_sentinel.server.github")


class GitHubClient:
    """Async GitHub REST API v3 client for PR Sentinel."""

    def __init__(self, token: str, base_url: str = "https://api.github.com"):
        self.token = token
        self.base_url = base_url.rstrip("/")
        self.headers = {
            "Accept": "application/vnd.github.v3+json",
            "User-Agent": "PR-Sentinel-Bot",
        }
        if self.token:
            self.headers["Authorization"] = f"token {self.token}"

    async def fetch_pull_request_files(
        self, owner: str, repo: str, pull_number: int
    ) -> list[dict[str, Any]]:
        """
        Fetches the list of touched files and unified diff patches for a PR.
        Returns list of dicts: [{"filename": ..., "status": ..., "patch": ...}]
        """
        url = f"{self.base_url}/repos/{owner}/{repo}/pulls/{pull_number}/files"
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(url, headers=self.headers)
            response.raise_for_status()
            return response.json()

    async def fetch_file_content(
        self, owner: str, repo: str, path: str, ref: str
    ) -> str:
        """Fetches the full text content of a file at a specific Git ref."""
        url = f"{self.base_url}/repos/{owner}/{repo}/contents/{path}?ref={ref}"
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(url, headers=self.headers)
            if response.status_code == 404:
                return ""
            response.raise_for_status()
            data = response.json()
            content_b64 = data.get("content", "")
            if not content_b64:
                return ""
            return base64.b64decode(content_b64).decode("utf-8", errors="replace")

    async def post_comment(
        self, owner: str, repo: str, pull_number: int, body: str
    ) -> dict[str, Any]:
        """Posts a review summary comment to the PR timeline."""
        url = f"{self.base_url}/repos/{owner}/{repo}/issues/{pull_number}/comments"
        payload = {"body": body}
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(url, headers=self.headers, json=payload)
            response.raise_for_status()
            return response.json()

    async def set_commit_status(
        self,
        owner: str,
        repo: str,
        sha: str,
        state: str = "success",
        description: str = "PR Sentinel: Verified Clean",
        context: str = "pr-sentinel/advisory",
        target_url: str = "",
    ) -> dict[str, Any]:
        """
        Sets an advisory commit status check badge on GitHub.
        Always defaults to state='success' (advisory posture; never blocks merge).
        """
        url = f"{self.base_url}/repos/{owner}/{repo}/statuses/{sha}"
        payload = {
            "state": state,
            "description": description[:140],
            "context": context,
        }
        if target_url:
            payload["target_url"] = target_url

        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(url, headers=self.headers, json=payload)
            response.raise_for_status()
            return response.json()
