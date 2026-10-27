import logging
import os
from typing import Any
from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Request, Response, status

load_dotenv()

from src.pr_sentinel.layers.layer5_delivery import reconcile_commit_update, render_pr_summary
from src.pr_sentinel.llm.client import LLMClient
from src.pr_sentinel.models.blackboard import BlackBoard, PRMetadata
from src.pr_sentinel.pipeline import run_pipeline
from src.pr_sentinel.server.github import GitHubClient
from src.pr_sentinel.server.security import verify_github_signature

logging.basicConfig(level=logging.INFO, format="[%(asctime)s] [%(levelname)s] %(message)s")
logger = logging.getLogger("pr_sentinel.server")

app = FastAPI(
    title="PR Sentinel",
    description="Advisory AI Pull Request Reviewer with Multi-Party Adversarial Pipeline",
    version="3.0.0",
)

# Global in-memory cache of Blackboards by PR ID: {pr_id: BlackBoard}
PR_CACHE: dict[int, BlackBoard] = {}


async def run_pr_review_job(
    owner: str,
    repo: str,
    pr_number: int,
    commit_sha: str,
    github_client: GitHubClient,
    llm_client: LLMClient,
):
    """Background worker job to review a PR commit."""
    logger.info(f"🚀 Starting background review for {owner}/{repo} PR #{pr_number} (commit={commit_sha[:7]})")
    try:
        # 1. Fetch changed files from GitHub
        raw_files = await github_client.fetch_pull_request_files(owner, repo, pr_number)

        # 2. Reconcile blackboard with multi-commit diff caching
        old_bb = PR_CACHE.get(pr_number)
        new_meta = PRMetadata(pr_id=pr_number, commit_sha=commit_sha)
        new_bb = reconcile_commit_update(
            previous_bb=old_bb,
            current_meta=new_meta,
            raw_files=raw_files,
        )

        # 3. Populate full content for pending files
        for path, file_rec in new_bb.files.items():
            if file_rec.review_status == "PENDING" and file_rec.status != "deleted":
                content = await github_client.fetch_file_content(owner, repo, path, commit_sha)
                file_rec.full_content = content

        # 4. Run adversarial pipeline (Reviewer -> Defender -> Judge)
        final_bb = run_pipeline(new_bb, llm_client)
        PR_CACHE[pr_number] = final_bb

        # 5. Render summary report
        summary_md = render_pr_summary(final_bb)

        # 6. Post review comment to GitHub PR timeline
        await github_client.post_comment(owner, repo, pr_number, summary_md)

        # 7. Post advisory GitHub commit status check (always state='success')
        has_issues = bool(final_bb.confirmed_findings)
        status_desc = (
            f"PR Sentinel: {len(final_bb.confirmed_findings)} advisory issues found"
            if has_issues
            else "PR Sentinel: Verified Clean"
        )
        await github_client.set_commit_status(
            owner=owner,
            repo=repo,
            sha=commit_sha,
            state="success",
            description=status_desc,
        )
        logger.info(f"🏁 Finished review for PR #{pr_number}: {status_desc}")

    except Exception as e:
        logger.exception(f"❌ Error during PR review job for PR #{pr_number}: {e}")


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "ok", "service": "PR Sentinel", "version": "3.0.0"}


@app.post("/webhook", status_code=status.HTTP_202_ACCEPTED)
async def github_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    x_github_event: str = Header(None, alias="X-GitHub-Event"),
    x_hub_signature_256: str = Header(None, alias="X-Hub-Signature-256"),
):
    """
    Intake endpoint for GitHub webhook deliveries.
    Verifies HMAC signature, validates event, returns 202 Accepted in < 50ms,
    and enqueues the review job into BackgroundTasks.
    """
    secret = os.getenv("GITHUB_WEBHOOK_SECRET", "")
    raw_body = await request.body()

    # 1. Verify HMAC SHA-256 signature
    if secret:
        if not verify_github_signature(raw_body, x_hub_signature_256, secret):
            logger.warning("Rejected webhook: Invalid or missing X-Hub-Signature-256")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid webhook signature",
            )

    # 2. Only process pull_request events
    if x_github_event != "pull_request":
        return Response(content='{"status":"ignored","reason":"not_pull_request"}', media_type="application/json")

    payload: dict[str, Any] = await request.json()
    action = payload.get("action", "")
    if action not in ("opened", "synchronize", "reopened"):
        return Response(
            content=f'{{"status":"ignored","reason":"action_{action}_ignored"}}',
            media_type="application/json",
        )

    pr_data = payload.get("pull_request", {})
    repo_data = payload.get("repository", {})
    pr_number = pr_data.get("number")
    head_sha = pr_data.get("head", {}).get("sha")
    owner = repo_data.get("owner", {}).get("login") or repo_data.get("owner", {}).get("name")
    repo = repo_data.get("name")

    if not all([pr_number, head_sha, owner, repo]):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing required pull_request or repository fields in payload",
        )

    token = os.getenv("GITHUB_TOKEN", "")
    github_client = GitHubClient(token=token)
    llm_client = LLMClient()

    # 3. Offload review to FastAPI BackgroundTasks to beat 10s deadline
    background_tasks.add_task(
        run_pr_review_job,
        owner=owner,
        repo=repo,
        pr_number=int(pr_number),
        commit_sha=str(head_sha),
        github_client=github_client,
        llm_client=llm_client,
    )

    return {
        "status": "accepted",
        "action": action,
        "pr": pr_number,
        "commit": head_sha[:7],
    }
