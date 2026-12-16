"""Process-wide TikTok HTTP client(s). Tests swap these with set_clients()."""

import httpx

from app.config import settings
from app.tiktok.client import TikTokClient

_http: httpx.AsyncClient | None = None
_client: TikTokClient | None = None


def get_http() -> httpx.AsyncClient:
    global _http
    if _http is None:
        _http = httpx.AsyncClient(timeout=httpx.Timeout(30.0))
    return _http


def get_client() -> TikTokClient:
    global _client
    if _client is None:
        _client = TikTokClient(
            settings.tiktok_app_key, settings.tiktok_app_secret, settings.tiktok_api_base, http=get_http()
        )
    return _client


def set_clients(client: TikTokClient | None, http: httpx.AsyncClient | None) -> None:
    global _client, _http
    _client, _http = client, http


async def close() -> None:
    global _client, _http
    if _http is not None:
        await _http.aclose()
    _client, _http = None, None
