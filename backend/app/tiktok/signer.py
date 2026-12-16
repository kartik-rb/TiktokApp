"""TikTok Shop Open API request signing (see docs/04-tiktok-api.md)."""

import hashlib
import hmac
from collections.abc import Mapping

EXCLUDED_KEYS = frozenset({"sign", "access_token"})


def build_sign_string(
    path: str,
    params: Mapping[str, object],
    body: str | bytes | None = None,
    content_type: str = "application/json",
) -> str:
    keys = sorted(k for k in params if k not in EXCLUDED_KEYS)
    s = path + "".join(f"{k}{params[k]}" for k in keys)
    if body and "multipart/form-data" not in content_type.lower():
        s += body.decode("utf-8") if isinstance(body, bytes) else body
    return s


def generate_sign(
    path: str,
    params: Mapping[str, object],
    app_secret: str,
    body: str | bytes | None = None,
    content_type: str = "application/json",
) -> str:
    wrapped = app_secret + build_sign_string(path, params, body, content_type) + app_secret
    return hmac.new(app_secret.encode("utf-8"), wrapped.encode("utf-8"), hashlib.sha256).hexdigest()
