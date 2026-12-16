from urllib.parse import parse_qsl, urlparse

import httpx
import pytest

from app.config import settings
from app.services import context
from app.tiktok.client import TikTokAPIError
from app.tiktok.signer import generate_sign
from tests.conftest import API, tt_ok


async def test_signed_request(tt):
    route = tt.post(f"{API}/order/202309/orders/search").mock(return_value=httpx.Response(200, json=tt_ok({"orders": []})))
    data = await context.get_client().request(
        "POST", "/order/202309/orders/search", access_token="tok", shop_cipher="CIPH", params={"page_size": 10}, body={"a": 1}
    )
    assert data == {"orders": []}
    req = route.calls.last.request
    q = dict(parse_qsl(urlparse(str(req.url)).query))
    assert q["app_key"] == settings.tiktok_app_key and q["shop_cipher"] == "CIPH" and q["page_size"] == "10"
    assert req.headers["x-tts-access-token"] == "tok"
    sign = q.pop("sign")
    assert sign == generate_sign("/order/202309/orders/search", q, settings.tiktok_app_secret, req.content.decode())


async def test_retries_on_429(tt):
    route = tt.get(f"{API}/authorization/202309/shops").mock(
        side_effect=[httpx.Response(429, json={}), httpx.Response(503, text="busy"), httpx.Response(200, json=tt_ok({"shops": []}))]
    )
    assert await context.get_client().request("GET", "/authorization/202309/shops", access_token="t") == {"shops": []}
    assert route.call_count == 3


async def test_api_error(tt):
    tt.get(f"{API}/authorization/202309/shops").mock(
        return_value=httpx.Response(200, json={"code": 105002, "message": "expired", "request_id": "r"})
    )
    with pytest.raises(TikTokAPIError) as ei:
        await context.get_client().request("GET", "/authorization/202309/shops", access_token="t")
    assert ei.value.is_token_error and ei.value.request_id == "r"


async def test_scope_error_is_not_token_error(tt):
    tt.get(f"{API}/authorization/202309/shops").mock(
        return_value=httpx.Response(401, json={"code": 105005, "message": "Access denied", "request_id": "r"})
    )
    with pytest.raises(TikTokAPIError) as ei:
        await context.get_client().request("GET", "/authorization/202309/shops", access_token="t")
    assert ei.value.is_scope_error and not ei.value.is_token_error
