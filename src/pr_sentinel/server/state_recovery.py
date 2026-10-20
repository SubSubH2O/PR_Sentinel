import re
from typing import Any, Optional
from src.pr_sentinel.models.state import PostedComment, PRState

MARKER_PATTERN = re.compile(r"<!--\s*prbot:(.*?)\s*-->")


def parse_comment_marker(body: str) -> Optional[dict[str, str]]:
    """Extracts key-value pairs from an HTML comment marker in the body.

    Supports:
      <!-- prbot:fp=123 -->
      <!-- prbot:fp=123;cat=secret;sev=blocker;status=open -->
    """
    match = MARKER_PATTERN.search(body)
    if not match:
        return None

    raw_props = match.group(1).strip()
    result = {}
    for part in raw_props.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            result[k.strip()] = v.strip()
    return result if result else None


def reconstruct_pr_state(pr_id: int, github_comments: list[dict[str, Any]]) -> PRState:
    """Reconstructs a PRState instance directly from GitHub review comments.

    Enables restart-safe operation with zero external database dependencies.
    """
    posted: list[PostedComment] = []

    for c in github_comments:
        body = c.get("body", "")
        props = parse_comment_marker(body)
        if not props or "fp" not in props:
            continue

        fingerprint = props["fp"]
        category = props.get("cat", "runtime_error")
        severity_val = props.get("sev", "warning")
        status_val = props.get("status", "open")

        if severity_val not in ("blocker", "warning", "info"):
            severity_val = "warning"
        if status_val not in ("open", "resolved", "warned"):
            status_val = "open"

        path = c.get("path", "")
        line = c.get("line") or c.get("original_line") or 1
        comment_id = c.get("id")

        posted.append(
            PostedComment(
                comment_id=comment_id,
                fingerprint=fingerprint,
                path=path,
                line=int(line),
                category=category,
                severity=severity_val,
                status=status_val,
            )
        )

    return PRState(pr_id=pr_id, posted=posted)
