import hashlib
import hmac
import json
import os
import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch

from src.pr_sentinel.server.app import app

client = TestClient(app)


def _make_sig(body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


def test_health_endpoint():
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "service": "PR Sentinel"}


def test_ping_event():
    with patch.dict(os.environ, {"WEBHOOK_SECRET": "test-secret"}):
        body = b'{"zen": "Keep it logically awesome."}'
        sig = _make_sig(body, "test-secret")
        res = client.post(
            "/webhook",
            content=body,
            headers={"X-GitHub-Event": "ping", "X-Hub-Signature-256": sig},
        )
        assert res.status_code == 200
        assert res.json() == {"status": "pong"}


def test_invalid_signature_rejected():
    with patch.dict(os.environ, {"WEBHOOK_SECRET": "test-secret"}):
        body = b'{"action": "opened"}'
        res = client.post(
            "/webhook",
            content=body,
            headers={"X-GitHub-Event": "pull_request", "X-Hub-Signature-256": "sha256=badbadbad"},
        )
        assert res.status_code == 401
        assert res.json() == {"detail": "Invalid signature"}


def test_ignored_non_pr_event():
    with patch.dict(os.environ, {"WEBHOOK_SECRET": "test-secret"}):
        body = b'{"ref": "refs/heads/main"}'
        sig = _make_sig(body, "test-secret")
        res = client.post(
            "/webhook",
            content=body,
            headers={"X-GitHub-Event": "push", "X-Hub-Signature-256": sig},
        )
        assert res.status_code == 200
        assert res.json()["status"] == "ignored"
        assert "unhandled_event_push" in res.json()["reason"]


def test_ignored_unhandled_pr_action():
    with patch.dict(os.environ, {"WEBHOOK_SECRET": "test-secret"}):
        payload = {"action": "labeled", "pull_request": {"number": 10}}
        body = json.dumps(payload).encode("utf-8")
        sig = _make_sig(body, "test-secret")
        res = client.post(
            "/webhook",
            content=body,
            headers={"X-GitHub-Event": "pull_request", "X-Hub-Signature-256": sig},
        )
        assert res.status_code == 200
        assert res.json()["status"] == "ignored"
        assert "unhandled_action_labeled" in res.json()["reason"]


def test_valid_pr_opened_dispatches_review():
    with patch.dict(os.environ, {"WEBHOOK_SECRET": "test-secret"}):
        payload = {
            "action": "opened",
            "repository": {"owner": {"login": "SubSubH2O"}, "name": "PR_Sentinel"},
            "pull_request": {
                "number": 42,
                "head": {"sha": "abc1234"},
                "base": {"ref": "main"},
                "user": {"login": "dev"},
            },
        }
        body = json.dumps(payload).encode("utf-8")
        sig = _make_sig(body, "test-secret")

        with patch("src.pr_sentinel.server.app.run_pr_review_pipeline") as mock_pipeline:
            res = client.post(
                "/webhook",
                content=body,
                headers={"X-GitHub-Event": "pull_request", "X-Hub-Signature-256": sig},
            )
            assert res.status_code == 202
            assert res.json()["status"] == "processing"
            assert res.json()["pr_number"] == 42
            assert res.json()["action"] == "opened"
            mock_pipeline.assert_called_once()
