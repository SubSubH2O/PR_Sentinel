import json
import logging
import os
import sys
from pathlib import Path
from typing import Any, Optional

# Ensure project root is on sys.path regardless of execution directory
ROOT_DIR = Path(__file__).resolve().parent.parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from src.pr_sentinel.llm.ollama import OllamaClient
from src.pr_sentinel.models.blackboard import PRMeta
from src.pr_sentinel.phase0.runner import run_phase0
from src.pr_sentinel.phase1.orchestrator import run_orchestrator
from src.pr_sentinel.phase2.runner import run_phase2
from src.pr_sentinel.server.github import (
    fetch_pr_comments,
    fetch_pr_files,
    post_inline_comment,
    post_pr_summary_comment,
    set_commit_status,
)
from src.pr_sentinel.server.security import verify_github_signature
from src.pr_sentinel.server.state_recovery import reconstruct_pr_state

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
load_dotenv()
logger = logging.getLogger("pr_sentinel.server.app")

app = FastAPI(
    title="PR Sentinel",
    version="0.2.0",
    description="Automated AI PR Reviewer with zero-block posture & restart safety",
)


def run_pr_review_pipeline(payload: dict[str, Any], token: Optional[str] = None) -> None:
    """Executes the full review pipeline in the background and posts results to GitHub."""
    github_token = token or os.getenv("GITHUB_TOKEN", "")
    if not github_token:
        logger.error("No GITHUB_TOKEN configured; skipping PR review execution.")
        return

    try:
        repo_data = payload.get("repository", {})
        owner = repo_data.get("owner", {}).get("login", "")
        repo = repo_data.get("name", "")

        pr_data = payload.get("pull_request", {})
        pr_number = pr_data.get("number")
        head_sha = pr_data.get("head", {}).get("sha", "")
        base_ref = pr_data.get("base", {}).get("ref", "main")
        head_ref = pr_data.get("head", {}).get("ref", "feat")
        author = pr_data.get("user", {}).get("login", "unknown")

        if not (owner and repo and pr_number and head_sha):
            logger.error("Incomplete webhook payload; missing owner/repo/pr_number/head_sha.")
            return

        logger.info("Starting review for %s/%s PR #%d at commit %s", owner, repo, pr_number, head_sha[:7])
        print(f"\n{'='*55}", flush=True)
        print(f"--> [PR #{pr_number}] Starting Review for {owner}/{repo} (commit {head_sha[:7]})", flush=True)

        # 1. Fetch touched files and existing comments for restart-safe recovery
        raw_files = fetch_pr_files(owner, repo, pr_number, github_token)
        existing_comments = fetch_pr_comments(owner, repo, pr_number, github_token)
        state = reconstruct_pr_state(pr_number, existing_comments)
        print(f"--> [PR #{pr_number}] Fetched {len(raw_files)} files, {len(existing_comments)} existing comments", flush=True)

        meta = PRMeta(
            pr_id=pr_number,
            base=base_ref,
            head=head_ref,
            head_sha=head_sha,
            author=author,
        )

        # 2. Phase 0: Pre-AI Deterministic Triage
        bb, _ = run_phase0(meta, raw_files)
        print(f"--> [PR #{pr_number}] Phase 0: {len(bb.logic_files)} logic, {len(bb.non_logic_files)} non-logic, {len(bb.secret_candidates)} secrets", flush=True)

        # 3. Phase 1: AI Orchestrator with Deterministic Policy & Semantic Tools
        client = OllamaClient()
        tool_callers = client.get_tool_callers()
        bb, is_completed = run_orchestrator(bb, tool_callers=tool_callers)

        # 4. Phase 2: Deduplication & Rendering
        p2_out = run_phase2(bb, is_phase1_completed=is_completed, state=state)
        print(f"--> [PR #{pr_number}] Phase 2: Result={p2_out.result}, {len(p2_out.inline_comments)} inline comment(s)", flush=True)

        # 5. Publish Inline Comments to GitHub
        for comment in p2_out.inline_comments:
            post_inline_comment(
                owner=owner,
                repo=repo,
                pull_number=pr_number,
                commit_sha=head_sha,
                path=comment["path"],
                line=comment["line"],
                body=comment["body"],
                token=github_token,
            )

        # 6. Publish Summary Comment to PR Conversation
        if p2_out.review_summary:
            post_pr_summary_comment(
                owner=owner,
                repo=repo,
                pull_number=pr_number,
                body=p2_out.review_summary,
                token=github_token,
            )
            print(f"--> [PR #{pr_number}] Posted summary comment to PR conversation", flush=True)

        # 7. Set Commit Status (ADR-022: Pure Advisory Model always uses state='success')
        desc = p2_out.status_description or ("PR Sentinel: Clean" if p2_out.result == "CLEAN" else "PR Sentinel: Findings")
        set_commit_status(
            owner=owner,
            repo=repo,
            sha=head_sha,
            state="success",
            description=desc,
            token=github_token,
        )
        print(f"--> [PR #{pr_number}] Commit status set to 'success' ({desc})", flush=True)
        print(f"{'='*55}\n", flush=True)

        logger.info("Finished review for %s/%s PR #%d", owner, repo, pr_number)

    except Exception as e:
        logger.exception("Error executing PR review pipeline: %s", e)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "PR Sentinel"}


@app.post("/webhook")
async def github_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    x_github_event: Optional[str] = Header(None, alias="X-GitHub-Event"),
    x_hub_signature_256: Optional[str] = Header(None, alias="X-Hub-Signature-256"),
) -> Response:
    """GitHub Webhook Receiver: validates HMAC, filters events, and dispatches background review."""
    raw_body = await request.body()
    webhook_secret = os.getenv("WEBHOOK_SECRET", "")

    # 1. Timing-safe HMAC signature verification
    if webhook_secret:
        if not verify_github_signature(raw_body, webhook_secret, x_hub_signature_256):
            raise HTTPException(status_code=401, detail="Invalid signature")

    # 2. Event filtering
    if x_github_event == "ping":
        return JSONResponse(status_code=200, content={"status": "pong"})

    if x_github_event != "pull_request":
        return JSONResponse(status_code=200, content={"status": "ignored", "reason": f"unhandled_event_{x_github_event}"})

    # 3. Payload parsing & action filtering
    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON payload")

    action = payload.get("action")
    if action not in ("opened", "synchronize", "reopened"):
        return JSONResponse(status_code=200, content={"status": "ignored", "reason": f"unhandled_action_{action}"})

    pr_number = payload.get("pull_request", {}).get("number")
    print(f"--> [Webhook] Received '{x_github_event}.{action}' for PR #{pr_number}. Queued background review (202 Accepted).", flush=True)

    # 4. Dispatch background review and return 202 immediately to beat GitHub 10s timeout
    background_tasks.add_task(run_pr_review_pipeline, payload)

    return JSONResponse(
        status_code=202,
        content={"status": "processing", "pr_number": pr_number, "action": action},
    )
