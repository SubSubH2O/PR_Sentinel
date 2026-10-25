import json
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from fastapi.testclient import TestClient

from src.pr_sentinel.server.app import app
from src.pr_sentinel.server.security import compute_github_signature, verify_github_signature


@pytest.fixture
def client():
    return TestClient(app)


def test_health_check_endpoint(client):
    """GET /health must return 200 OK."""
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_hmac_signature_verification_pure():
    """Verify compute and verify logic for HMAC SHA-256."""
    secret = "my_webhook_secret_123"
    payload = b'{"action": "opened"}'

    valid_sig = compute_github_signature(payload, secret)
    assert valid_sig.startswith("sha256=")
    assert verify_github_signature(payload, valid_sig, secret)

    # Invalid signature
    assert not verify_github_signature(payload, "sha256=invalid", secret)
    # Tampered payload
    assert not verify_github_signature(b'{"action": "tampered"}', valid_sig, secret)
    # Missing sha256 prefix
    assert not verify_github_signature(payload, "invalid_sig", secret)
    # Empty secret skips verification
    assert verify_github_signature(payload, None, "")


def test_webhook_rejects_invalid_signature(client, monkeypatch):
    """Webhook must return 401 Unauthorized if HMAC signature is invalid."""
    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", "super_secret")

    payload = json.dumps({"action": "opened"}).encode()
    response = client.post(
        "/webhook",
        content=payload,
        headers={
            "X-GitHub-Event": "pull_request",
            "X-Hub-Signature-256": "sha256=badsignature",
            "Content-Type": "application/json",
        },
    )
    assert response.status_code == 401
    assert "Invalid webhook signature" in response.json()["detail"]


def test_webhook_ignores_non_pull_request_events(client):
    """Events like 'push' or 'issues' must return 200 with status=ignored."""
    response = client.post(
        "/webhook",
        json={"ref": "refs/heads/main"},
        headers={"X-GitHub-Event": "push"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "ignored"
    assert response.json()["reason"] == "not_pull_request"


def test_webhook_ignores_unsupported_pr_actions(client):
    """PR actions like 'labeled' or 'closed' must return 200 with status=ignored."""
    response = client.post(
        "/webhook",
        json={"action": "labeled", "pull_request": {"number": 1}},
        headers={"X-GitHub-Event": "pull_request"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "ignored"
    assert "action_labeled_ignored" in response.json()["reason"]


def test_webhook_accepts_valid_pr_event_and_enqueues_background_task(client, monkeypatch):
    """Valid pull_request.opened event must return 202 Accepted and enqueue background task."""
    secret = "secret123"
    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", secret)

    payload_dict = {
        "action": "opened",
        "pull_request": {
            "number": 42,
            "head": {"sha": "c0ffee1234567890"},
        },
        "repository": {
            "name": "demo-repo",
            "owner": {"login": "demo-org"},
        },
    }
    payload_bytes = json.dumps(payload_dict).encode()
    sig = compute_github_signature(payload_bytes, secret)

    with patch("src.pr_sentinel.server.app.run_pr_review_job") as mock_job:
        response = client.post(
            "/webhook",
            content=payload_bytes,
            headers={
                "X-GitHub-Event": "pull_request",
                "X-Hub-Signature-256": sig,
                "Content-Type": "application/json",
            },
        )
        assert response.status_code == 202
        data = response.json()
        assert data["status"] == "accepted"
        assert data["pr"] == 42
        assert data["commit"] == "c0ffee1"

        # Verify background task was enqueued and executed
        mock_job.assert_called_once()
        kwargs = mock_job.call_args.kwargs
        assert kwargs["owner"] == "demo-org"
        assert kwargs["repo"] == "demo-repo"
        assert kwargs["pr_number"] == 42
        assert kwargs["commit_sha"] == "c0ffee1234567890"
