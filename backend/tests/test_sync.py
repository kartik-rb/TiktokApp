import json
import time
from datetime import date

import httpx
from sqlalchemy import select

from app.models import AnalyticsRevision, Order, OrderLineItem, OrderRevision, ShopDailyMetric
from app.services import sync, tokens
from tests.conftest import API, AUTH, tt_ok

SEARCH = f"{API}/order/202309/orders/search"


def make_order(oid, status="AWAITING_SHIPMENT", total="100000", n_items=1, ts=1764640000):
    return {
        "id": oid,
        "status": status,
        "create_time": ts,
        "paid_time": ts + 60,
        "update_time": ts + 120,
        "user_id": f"u{oid}",
        "payment": {"currency": "IDR", "total_amount": total, "sub_total": total, "shipping_fee": "0"},
        "line_items": [
            {"id": f"{oid}-{i}", "product_id": "p1", "product_name": "Serum", "sku_id": "s1", "sale_price": "50000"}
            for i in range(n_items)
        ],
        "recipient_address": {"region_code": "ID"},
    }


async def test_backfill_paginates_and_upserts(session, tt, shop):
    route = tt.post(SEARCH).mock(
        side_effect=[
            httpx.Response(200, json=tt_ok({"orders": [make_order("1"), make_order("2", n_items=2)], "next_page_token": "p2"})),
            httpx.Response(200, json=tt_ok({"orders": [make_order("3")], "next_page_token": ""})),
        ]
    )
    assert await sync.backfill_shop(session, shop, days=30) == 3
    assert route.call_count == 2
    assert dict(route.calls[1].request.url.params)["page_token"] == "p2"
    assert "create_time_ge" in json.loads(route.calls[0].request.content)
    assert shop.last_order_sync_at is not None
    o2 = await session.get(Order, "2")
    assert o2.units == 2 and str(o2.total_amount) == "100000.00"

    # Incremental: order 1 cancelled, line items replaced.
    route2 = tt.post(SEARCH).mock(
        return_value=httpx.Response(200, json=tt_ok({"orders": [make_order("1", status="CANCELLED", n_items=3)]}))
    )
    assert await sync.incremental_sync_shop(session, shop) == 1
    body = json.loads(route2.calls.last.request.content)
    assert "update_time_ge" in body
    session.expire_all()
    o1 = await session.get(Order, "1")
    assert o1.status == "CANCELLED"
    items = (await session.execute(select(OrderLineItem).where(OrderLineItem.order_id == "1"))).scalars().all()
    assert len(items) == 3
    assert len((await session.execute(select(Order))).scalars().all()) == 3
    revision = (await session.execute(select(OrderRevision).where(OrderRevision.order_id == "1"))).scalar_one()
    assert revision.previous_status == "AWAITING_SHIPMENT"
    assert revision.new_status == "CANCELLED"
    assert revision.previous_units == 1
    assert revision.new_units == 3
    assert "status" in revision.changed_fields
    assert "units" in revision.changed_fields


async def test_token_error_triggers_refresh_and_retry(session, tt, shop):
    now = int(time.time())
    tt.post(SEARCH).mock(
        side_effect=[
            httpx.Response(200, json={"code": 105002, "message": "access token expired", "request_id": "r"}),
            httpx.Response(200, json=tt_ok({"orders": [make_order("9")]})),
        ]
    )
    refresh = tt.get(f"{AUTH}/api/v2/token/refresh").mock(
        return_value=httpx.Response(
            200,
            json=tt_ok({"access_token": "fresh", "access_token_expire_in": now + 86400 * 7, "refresh_token": "r2",
                        "refresh_token_expire_in": now + 86400 * 60, "open_id": "open_1"}),
        )
    )
    assert await sync.backfill_shop(session, shop, days=1) == 1
    assert refresh.called
    assert tokens.decrypt(shop.account.access_token_enc) == "fresh"


async def test_analytics_parse_and_store(session, tt, shop):
    tt.get(url__regex=rf"{API}/analytics/\d+/shop/performance.*").mock(
        return_value=httpx.Response(
            200,
            json=tt_ok({"performance": {"intervals": [
                {"start_date": "2026-11-30", "end_date": "2026-12-01", "gmv": {"amount": "1500000", "currency": "IDR"},
                 "orders": 12, "units_sold": 20, "buyers": 11},
                {"start_date": "2026-12-01", "end_date": "2026-12-02", "gmv": [{"amount": "100", "currency": "IDR"}, {"amount": "50"}],
                 "orders": 2},
            ]}}),
        )
    )
    assert await sync.sync_analytics_shop(session, shop) == 2
    rows = (await session.execute(select(ShopDailyMetric).order_by(ShopDailyMetric.date))).scalars().all()
    assert [(str(r.date), int(r.gmv), r.orders) for r in rows] == [("2026-11-30", 1500000, 12), ("2026-12-01", 150, 2)]
    # Historical closed days are frozen after the first snapshot.
    assert await sync.sync_analytics_shop(session, shop) == 0
    assert len((await session.execute(select(ShopDailyMetric))).scalars().all()) == 2


async def test_analytics_freezes_old_closed_days(session, tt, shop, monkeypatch):
    from datetime import datetime, timezone

    monkeypatch.setattr(sync, "utcnow", lambda: datetime(2026, 12, 2, 3, 0, tzinfo=timezone.utc))
    monkeypatch.setattr(sync.settings, "analytics_freeze_after_days", 15)
    tt.get(url__regex=rf"{API}/analytics/\d+/shop/performance.*").mock(
        return_value=httpx.Response(
            200,
            json=tt_ok({"performance": {"intervals": [
                {"start_date": "2026-11-10", "end_date": "2026-11-11", "gmv": {"amount": "100", "currency": "IDR"}},
                {"start_date": "2026-12-01", "end_date": "2026-12-02", "gmv": {"amount": "200", "currency": "IDR"}},
            ]}}),
        )
    )
    assert await sync.sync_analytics_shop(session, shop) == 2

    tt.get(url__regex=rf"{API}/analytics/\d+/shop/performance.*").mock(
        return_value=httpx.Response(
            200,
            json=tt_ok({"performance": {"intervals": [
                {"start_date": "2026-11-10", "end_date": "2026-11-11", "gmv": {"amount": "999", "currency": "IDR"}},
                {"start_date": "2026-12-01", "end_date": "2026-12-02", "gmv": {"amount": "250", "currency": "IDR"}},
            ]}}),
        )
    )
    assert await sync.sync_analytics_shop(session, shop) == 1
    rows = (await session.execute(select(ShopDailyMetric).order_by(ShopDailyMetric.date))).scalars().all()
    assert [(str(r.date), int(r.gmv)) for r in rows] == [
        ("2026-11-10", 100),
        ("2026-12-01", 250),
    ]
    revisions = (
        await session.execute(
            select(AnalyticsRevision).where(AnalyticsRevision.date == date(2026, 12, 1)).order_by(AnalyticsRevision.observed_at)
        )
    ).scalars().all()
    assert [int(r.gmv) for r in revisions] == [200, 250]


async def test_empty_order_sync_runs_are_not_logged(session):
    from app.models import SyncRun

    async with sync.track_run("order_sync", None, log_empty=False) as state:
        state["items"] = 0
    async with sync.track_run("order_sync", None, log_empty=False) as state:
        state["items"] = 2
    try:
        async with sync.track_run("order_sync", None, log_empty=False):
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    runs = (await session.execute(select(SyncRun).order_by(SyncRun.id))).scalars().all()
    assert [(r.status, r.items) for r in runs] == [("ok", 2), ("error", 0)]
    assert await sync.prune_sync_runs() == 0


async def test_unchanged_orders_are_skipped(session, shop):
    assert await sync.upsert_orders(session, shop, [make_order("a"), make_order("b")]) == 2
    await session.commit()
    assert await sync.upsert_orders(session, shop, [make_order("a"), make_order("b")]) == 0
    assert await sync.upsert_orders(session, shop, [make_order("a", status="CANCELLED"), make_order("b")]) == 1
    await session.commit()
    assert await sync.upsert_orders(session, shop, [make_order("a", total="125000"), make_order("b")]) == 1
