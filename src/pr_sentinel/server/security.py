import hashlib
import hmac


def compute_github_signature(raw_body: bytes, secret: str) -> str:
    """Computes SHA-256 HMAC signature formatted as GitHub's X-Hub-Signature-256."""
    digest = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def verify_github_signature(
    raw_body: bytes,
    signature_header: str | None,
    secret: str,
) -> bool:
    """
    Verifies GitHub's X-Hub-Signature-256 header using timing-safe comparison.
    If secret is empty, signature verification is skipped (for development).
    """
    if not secret:
        return True

    if not signature_header or not signature_header.startswith("sha256="):
        return False

    expected_signature = compute_github_signature(raw_body, secret)
    return hmac.compare_digest(expected_signature, signature_header)
