import json

import httpx
from sqlalchemy import select

from app.config import settings
from app.main import app
from app.models import Order, WebhookEvent
from app.tiktok.webhook import compute_signature
from tests.conftest import API, tt_ok
from tests.test_sync import make_order


def client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def test_admin_token_required(session, shop, monkeypatch):
    monkeypatch.setattr(settings, "admin_token", "s3cret")
    async with client() as c:
        assert (await c.get("/api/metrics/live")).status_code == 401
        r = await c.get("/api/metrics/live", headers={"Authorization": "Bearer s3cret"})
        assert r.status_code == 200 and r.json()["currency"] == "IDR"
        assert (await c.get("/api/health")).status_code == 200


async def test_endpoints_smoke(session, shop):
    async with client() as c:
        for path in ["/api/accounts", "/api/shops", "/api/metrics/hourly", "/api/metrics/daily?days=7",
                     "/api/products/top", "/api/orders/recent", "/api/sync/status"]:
            r = await c.get(path)
            assert r.status_code == 200, (path, r.text)
        assert len((await c.get("/api/metrics/daily?days=7")).json()["days"]) == 7


async def test_main_app_serves_oauth_routes(session):
    async with client() as c:
        login = await c.get("/login", follow_redirects=False)
        callback = await c.get("/callback")
    assert login.status_code == 307
    assert login.headers["location"].startswith("https://services.tiktokshop.com/open/authorize?")
    assert callback.status_code == 400
    assert "tiktok-auth-failed" in callback.text


async def test_webhook_flow(session, tt, shop):
    tt.get(url__regex=rf"{API}/order/202309/orders\?.*").mock(
        return_value=httpx.Response(200, json=tt_ok({"orders": [make_order("555", status="AWAITING_SHIPMENT")]}))
    )
    payload = {"type": 1, "tts_notification_id": "n1", "shop_id": "7000", "timestamp": 1,
               "data": {"order_id": "555", "order_status": "AWAITING_SHIPMENT"}}
    raw = json.dumps(payload).encode()
    async with client() as c:
        assert (await c.post("/api/webhooks/tiktok", content=raw, headers={"Authorization": "bad"})).status_code == 401
        sig = compute_signature(settings.tiktok_app_key, settings.tiktok_app_secret, raw)
        r = await c.post("/api/webhooks/tiktok", content=raw, headers={"Authorization": sig})
        assert r.status_code == 200 and r.json() == {"ok": True}
        r2 = await c.post("/api/webhooks/tiktok", content=raw, headers={"Authorization": sig})
        assert r2.json().get("duplicate") is True

    session.expire_all()
    assert (await session.get(Order, "555")) is not None
    ev = (await session.execute(select(WebhookEvent))).scalars().one()
    assert ev.processed_at is not None and ev.error is None
