"""Seller token get / refresh against auth.tiktok-shops.com."""

import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import httpx

from app.tiktok.client import TikTokAPIError


@dataclass
class TokenResult:
    access_token: str
    access_expires_at: datetime
    refresh_token: str
    refresh_expires_at: datetime | None
    open_id: str
    seller_name: str | None
    seller_base_region: str | None
    granted_scopes: list[str] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)


def _expiry(value: Any) -> datetime | None:
    """TikTok returns absolute UNIX timestamps; tolerate relative seconds just in case."""
    if value in (None, "", 0):
        return None
    v = int(value)
    if v < 1_000_000_000:  # relative seconds
        v = int(time.time()) + v
    return datetime.fromtimestamp(v, tz=timezone.utc)


def parse_token_response(payload: dict[str, Any]) -> TokenResult:
    if payload.get("code") not in (0, None):
        raise TikTokAPIError(payload.get("code"), payload.get("message", "token error"), payload.get("request_id"))
    d = payload.get("data") or {}
    if not d.get("access_token"):
        raise TikTokAPIError(payload.get("code"), f"no access_token in response: {payload}", payload.get("request_id"))
    return TokenResult(
        access_token=d["access_token"],
        access_expires_at=_expiry(d.get("access_token_expire_in")) or datetime.now(timezone.utc),
        refresh_token=d.get("refresh_token", ""),
        refresh_expires_at=_expiry(d.get("refresh_token_expire_in")),
        open_id=d.get("open_id", ""),
        seller_name=d.get("seller_name"),
        seller_base_region=d.get("seller_base_region"),
        granted_scopes=list(d.get("granted_scopes") or []),
        raw=d,
    )


async def _call(http: httpx.AsyncClient, url: str, params: dict[str, str]) -> TokenResult:
    resp = await http.get(url, params=params)
    try:
        payload = resp.json()
    except ValueError:
        raise TikTokAPIError(None, f"non-JSON token response: {resp.text[:300]}", http_status=resp.status_code)
    return parse_token_response(payload)


async def get_token(http: httpx.AsyncClient, auth_base: str, app_key: str, app_secret: str, auth_code: str) -> TokenResult:
    return await _call(
        http,
        auth_base.rstrip("/") + "/api/v2/token/get",
        {"app_key": app_key, "app_secret": app_secret, "auth_code": auth_code, "grant_type": "authorized_code"},
    )


async def refresh_token(http: httpx.AsyncClient, auth_base: str, app_key: str, app_secret: str, refresh: str) -> TokenResult:
    return await _call(
        http,
        auth_base.rstrip("/") + "/api/v2/token/refresh",
        {"app_key": app_key, "app_secret": app_secret, "refresh_token": refresh, "grant_type": "refresh_token"},
    )
