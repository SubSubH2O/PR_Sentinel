import hashlib
import hmac
import pytest
from src.pr_sentinel.server.security import verify_github_signature


def _make_signature(body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


def test_valid_signature():
    secret = "my-webhook-secret"
    body = b'{"action":"opened","pull_request":{"number":42}}'
    sig = _make_signature(body, secret)
    assert verify_github_signature(body, secret, sig) is True


def test_wrong_secret():
    secret = "my-webhook-secret"
    body = b'{"action":"opened"}'
    sig = _make_signature(body, "wrong-secret")
    assert verify_github_signature(body, secret, sig) is False


def test_tampered_payload():
    secret = "my-webhook-secret"
    body = b'{"action":"opened"}'
    sig = _make_signature(body, secret)
    tampered_body = b'{"action":"opened","hacked":true}'
    assert verify_github_signature(tampered_body, secret, sig) is False


def test_missing_header():
    secret = "my-webhook-secret"
    body = b'{"action":"opened"}'
    assert verify_github_signature(body, secret, None) is False
    assert verify_github_signature(body, secret, "") is False


def test_malformed_header():
    secret = "my-webhook-secret"
    body = b'{"action":"opened"}'
    sig = "sha1=1234567890abcdef"
    assert verify_github_signature(body, secret, sig) is False


def test_empty_secret():
    body = b'{"action":"opened"}'
    sig = _make_signature(body, "")
    assert verify_github_signature(body, "", sig) is False
