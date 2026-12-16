"""Low-level signed HTTP client for the TikTok Shop Open API."""

import asyncio
import json
import logging
import random
import time
from typing import Any

import httpx

from app.tiktok.signer import generate_sign

log = logging.getLogger("tiktok.client")

# Access-token expired / invalid. Verify against the current error-code list in Partner Center.
TOKEN_ERROR_CODES = frozenset({105001, 105002})
# App lacks the API scope/package for this endpoint (seen live: 105005 on analytics).
SCOPE_ERROR_CODES = frozenset({105005})


class TikTokAPIError(Exception):
    def __init__(self, code: int | None, message: str, request_id: str | None = None, http_status: int | None = None):
        super().__init__(f"[{code}] {message} (request_id={request_id}, http={http_status})")
        self.code = code
        self.message = message
        self.request_id = request_id
        self.http_status = http_status

    @property
    def is_token_error(self) -> bool:
        # A bare 401 without a TikTok code is treated as a token problem; coded 401s (e.g. 105005
        # "scope not granted") are permission errors and must not trigger a refresh.
        return self.code in TOKEN_ERROR_CODES or (self.http_status == 401 and self.code is None)

    @property
    def is_scope_error(self) -> bool:
        return self.code in SCOPE_ERROR_CODES


class TikTokClient:
    def __init__(
        self,
        app_key: str,
        app_secret: str,
        base_url: str,
        http: httpx.AsyncClient | None = None,
        max_retries: int = 4,
        backoff_base: float = 0.5,
    ):
        self.app_key = app_key
        self.app_secret = app_secret
        self.base_url = base_url.rstrip("/")
        self.http = http or httpx.AsyncClient(timeout=httpx.Timeout(30.0))
        self.max_retries = max_retries
        self.backoff_base = backoff_base

    async def aclose(self) -> None:
        await self.http.aclose()

    async def request(
        self,
        method: str,
        path: str,
        *,
        access_token: str,
        shop_cipher: str | None = None,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        body_str = json.dumps(body, separators=(",", ":"), ensure_ascii=False) if body is not None else None
        attempt = 0
        while True:
            query: dict[str, str] = {k: str(v) for k, v in (params or {}).items() if v is not None}
            query["app_key"] = self.app_key
            query["timestamp"] = str(int(time.time()))
            if shop_cipher:
                query["shop_cipher"] = shop_cipher
            query["sign"] = generate_sign(path, query, self.app_secret, body_str)

            headers = {"x-tts-access-token": access_token, "content-type": "application/json"}
            try:
                resp = await self.http.request(
                    method,
                    self.base_url + path,
                    params=query,
                    content=body_str.encode("utf-8") if body_str is not None else None,
                    headers=headers,
                )
            except httpx.TransportError as exc:
                if attempt < self.max_retries:
                    attempt += 1
                    await self._sleep(attempt, f"transport error {exc!r}", path)
                    continue
                raise TikTokAPIError(None, f"transport error: {exc!r}") from exc

            if resp.status_code == 429 or resp.status_code >= 500:
                if attempt < self.max_retries:
                    attempt += 1
                    await self._sleep(attempt, f"http {resp.status_code}", path)
                    continue

            try:
                payload = resp.json()
            except ValueError:
                raise TikTokAPIError(None, f"non-JSON response: {resp.text[:300]}", http_status=resp.status_code)

            code = payload.get("code")
            request_id = payload.get("request_id")
            if resp.status_code >= 400 or (code not in (0, None)):
                raise TikTokAPIError(code, payload.get("message") or resp.reason_phrase, request_id, resp.status_code)

            log.debug("tiktok %s %s ok request_id=%s", method, path, request_id)
            return payload.get("data") or {}

    async def _sleep(self, attempt: int, reason: str, path: str) -> None:
        delay = self.backoff_base * (2 ** (attempt - 1)) + random.uniform(0, self.backoff_base)
        log.warning("tiktok %s retry %d in %.2fs (%s)", path, attempt, delay, reason)
        await asyncio.sleep(delay)
