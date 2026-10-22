import hashlib
import hmac
from typing import Optional


def verify_github_signature(
    raw_body: bytes,
    secret: str,
    signature_header: Optional[str],
) -> bool:
    """Verifies that raw_body matches the HMAC SHA-256 signature from GitHub.

    Guarantees timing-attack safety via hmac.compare_digest.
    """
    if not secret or not signature_header or not signature_header.startswith("sha256="):
        return False

    computed = "sha256=" + hmac.new(
        secret.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()

    return hmac.compare_digest(computed, signature_header)
