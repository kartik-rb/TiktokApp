import httpx
from sqlalchemy import select

from app.config import settings
from app.models import SellerAccount, Shop
from app.services import auth_flow
from tests.conftest import API, AUTH, tt_ok
from tests.test_auth_flow import token_payload

SHOPS = tt_ok({"shops": [{"id": "7001", "name": "My ID Shop", "region": "ID", "cipher": "ROW_x"}]})


def test_auth_url_setting_takes_precedence(monkeypatch):
    monkeypatch.setattr(settings, "tiktok_auth_url", "https://services.tiktokshop.com/open/authorize?service_id=999")
    url, state = auth_flow.build_authorize_url("abc")
    assert url == "https://services.tiktokshop.com/open/authorize?service_id=999&state=abc"


def test_callback_bind_from_redirect_uri(monkeypatch):
    monkeypatch.setattr(settings, "tiktok_redirect_uri", "http://1.2.3.4:8080/callback")
    assert auth_flow.callback_bind() == (8080, "/callback")
    monkeypatch.setattr(settings, "tiktok_redirect_uri", "https://dataset-asean.e-genie.ai/callback")
    assert auth_flow.callback_bind() == (443, "/callback")


async def test_import_token_payload(session, tt):
    tt.get(f"{API}/authorization/202309/shops").mock(return_value=httpx.Response(200, json=SHOPS))
    account, shops = await auth_flow.connect_with_token_payload(session, token_payload())
    assert account.open_id == "open_xyz" and [s.shop_id for s in shops] == ["7001"]


async def test_callback_server_exchanges_code(session, tt, monkeypatch):
    monkeypatch.setattr(settings, "tiktok_redirect_uri", "http://1.2.3.4:8080/callback")
    monkeypatch.setattr(settings, "tiktok_auth_url", "https://services.tiktokshop.com/open/authorize?service_id=999")
    tok = tt.get(f"{AUTH}/api/v2/token/get").mock(return_value=httpx.Response(200, json=token_payload()))
    tt.get(f"{API}/authorization/202309/shops").mock(return_value=httpx.Response(200, json=SHOPS))
    tt.post(f"{API}/order/202309/orders/search").mock(return_value=httpx.Response(200, json=tt_ok({"orders": []})))
    tt.get(url__regex=rf"{API}/analytics/.*").mock(return_value=httpx.Response(200, json=tt_ok({"performance": {"intervals": []}})))

    from app.auth_server import build_app

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=build_app()), base_url="http://test") as c:
        r = await c.get("/login")
        assert r.status_code == 307 and r.headers["location"].startswith("https://services.tiktokshop.com/open/authorize?service_id=999&state=")
        assert (await c.get("/callback")).status_code == 400
        assert "tiktok-auth-failed" in (await c.get("/callback")).text
        r = await c.get("/callback", params={"code": "CODE1", "state": "x"})
        assert r.status_code == 200 and "Authorization complete" in r.text and "My ID Shop" in r.text
        assert "tiktok-auth-complete" in r.text and "window.close()" in r.text

    assert dict(tok.calls.last.request.url.params)["auth_code"] == "CODE1"
    session.expire_all()
    assert len((await session.execute(select(SellerAccount))).scalars().all()) == 1
    shop = (await session.execute(select(Shop))).scalar_one()
    assert shop.last_order_sync_at is not None  # background backfill ran


async def test_namespaced_paths_for_shared_ngrok_domain(session, monkeypatch):
    monkeypatch.setattr(settings, "tiktok_redirect_uri", "https://shared.ngrok-free.app/tiktok/callback")
    monkeypatch.setattr(settings, "tiktok_auth_url", "https://services.tiktokshop.com/open/authorize?service_id=999")
    assert auth_flow.callback_bind() == (443, "/tiktok/callback")
    assert auth_flow.login_path() == "/tiktok/login"

    from app.auth_server import build_app

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=build_app()), base_url="http://test") as c:
        assert (await c.get("/tiktok/login")).status_code == 307
        assert (await c.get("/tiktok/callback")).status_code == 400  # route exists (no code given)
        assert (await c.get("/login")).status_code == 404            # nothing squats on Shopee-style root routes
        assert (await c.get("/callback")).status_code == 404
