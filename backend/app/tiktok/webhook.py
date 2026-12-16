"""TikTok Shop webhook signature verification.

Authorization header == hex(HMAC_SHA256(key=app_secret, msg=app_key + raw_body)).
"""

import hashlib
import hmac

ORDER_STATUS_CHANGE = 1


def compute_signature(app_key: str, app_secret: str, raw_body: bytes) -> str:
    return hmac.new(app_secret.encode("utf-8"), app_key.encode("utf-8") + raw_body, hashlib.sha256).hexdigest()


def verify_signature(app_key: str, app_secret: str, raw_body: bytes, header_value: str | None) -> bool:
    if not header_value or not app_secret:
        return False
    expected = compute_signature(app_key, app_secret, raw_body)
    return hmac.compare_digest(expected, header_value.strip().lower())
