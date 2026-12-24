from datetime import date

import httpx
from sqlalchemy import func, select

from app.models import Order, OrderLineItem, SellerAccount, Shop, ShopDailyMetric
from app.services import sync
from tests.conftest import API, tt_ok
from tests.test_api import client
from tests.test_sync import make_order


async def test_connect_link(session):
    async with client() as c:
        r = await c.get("/api/auth/connect")
    assert r.status_code == 200
    assert r.json()["authorize_url"].startswith("https://services.tiktokshop.com/open/authorize?service_id=1234&state=")


async def test_exchange_pasted_redirect_url(session, tt, monkeypatch):
    from app.routers import shops as shops_router
    from tests.test_auth_flow import token_payload
    from tests.conftest import AUTH

    async def no_backfill(ids):
        pass

    monkeypatch.setattr(shops_router, "_backfill_new", no_backfill)
    route = tt.get(f"{AUTH}/api/v2/token/get").mock(return_value=httpx.Response(200, json=token_payload()))
    tt.get(f"{API}/authorization/202309/shops").mock(
        return_value=httpx.Response(200, json=tt_ok({"shops": [{"id": "7001", "name": "S", "region": "MY", "cipher": "c"}]}))
    )
    async with client() as c:
        r = await c.post("/api/auth/exchange", json={"code": "https://dataset-asean.e-genie.ai/callback?code=PASTED&state=x"})
        assert r.status_code == 200, r.text
        assert r.json()["shops"][0]["currency"] == "MYR"
        assert (await c.post("/api/auth/exchange", json={"code": "  "})).status_code == 400
    assert dict(route.calls.last.request.url.params)["auth_code"] == "PASTED"


async def test_disable_shop_hides_it_from_sync(session, shop):
    async with client() as c:
        r = await c.patch(f"/api/shops/{shop.id}", json={"is_active": False})
        assert r.status_code == 200 and r.json()["is_active"] is False
        assert (await c.patch("/api/shops/9999", json={"is_active": True})).status_code == 404
    assert await sync._active_shop_ids() == []


async def test_rediscover_adds_new_shop(session, tt, shop, monkeypatch):
    backfilled: list[list[int]] = []

    async def fake_backfill(ids):
        backfilled.append(ids)

    from app.routers import shops as shops_router

    monkeypatch.setattr(shops_router, "_backfill_new", fake_backfill)
    tt.get(f"{API}/authorization/202309/shops").mock(
        return_value=httpx.Response(200, json=tt_ok({"shops": [
            {"id": "7000", "name": "Test Shop ID", "region": "ID", "cipher": "ROW_cipher"},
            {"id": "7002", "name": "New TH Shop", "region": "TH", "cipher": "ROW_th"},
        ]}))
    )
    async with client() as c:
        r = await c.post(f"/api/accounts/{shop.account_id}/discover")
    assert r.status_code == 200, r.text
    body = r.json()
    assert sorted(s["shop_id"] for s in body["shops"]) == ["7000", "7002"]
    new = [s for s in body["shops"] if s["shop_id"] == "7002"][0]
    assert new["currency"] == "THB" and body["new_shop_ids"] == [new["id"]]
    assert backfilled == [[new["id"]]]


async def test_disconnect_account_removes_all_data(session, shop):
    rows, items = sync.parse_order(make_order("900", n_items=2))
    session.add(Order(shop_pk=shop.id, **rows))
    session.add_all(OrderLineItem(**i) for i in items)
    session.add(ShopDailyMetric(shop_pk=shop.id, date=date(2026, 1, 1), source="computed", gmv=1))
    await session.commit()

    async with client() as c:
        r = await c.delete(f"/api/accounts/{shop.account_id}")
        assert r.status_code == 200 and r.json() == {"deleted": True, "shops_removed": 1}
        assert (await c.delete(f"/api/accounts/{shop.account_id}")).status_code == 404

    session.expire_all()
    for model in (SellerAccount, Shop, Order, OrderLineItem, ShopDailyMetric):
        assert (await session.execute(select(func.count()).select_from(model))).scalar() == 0, model
