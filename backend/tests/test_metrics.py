from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from app.models import AnalyticsRevision, Order, OrderLineItem, OrderRevision, ShopDailyMetric
from app.services import metrics

UTC = timezone.utc
# 2026-12-02 03:00 UTC == 10:00 in Asia/Jakarta (UTC+7)
NOW = datetime(2026, 12, 2, 3, 0, tzinfo=UTC)


def order(oid, paid_utc, amount, status="AWAITING_SHIPMENT", units=1, user=None):
    return Order(
        order_id=oid, shop_pk=None, status=status, create_time=paid_utc, paid_time=paid_utc,
        total_amount=Decimal(amount), currency="IDR", units=units, buyer_user_id=user or f"u{oid}",
    )


async def seed(session, shop):
    rows = [
        order("t1", datetime(2026, 12, 2, 1, 0, tzinfo=UTC), "100", units=2),   # today 08:00 WIB
        order("t2", datetime(2026, 12, 1, 18, 0, tzinfo=UTC), "50"),            # today 01:00 WIB
        order("t3", datetime(2026, 12, 2, 2, 0, tzinfo=UTC), "999", status="UNPAID"),  # excluded
        order("t4", datetime(2026, 12, 2, 2, 30, tzinfo=UTC), "20", status="CANCELLED"),  # gross: included
        order("y1", datetime(2026, 12, 1, 2, 0, tzinfo=UTC), "70"),             # yesterday 09:00 WIB (before same time)
        order("y2", datetime(2026, 12, 1, 5, 0, tzinfo=UTC), "30"),             # yesterday 12:00 WIB (after same time)
        order("old", datetime(2026, 11, 30, 16, 59, tzinfo=UTC), "500"),        # 23:59 WIB on Nov 30
    ]
    for r in rows:
        r.shop_pk = shop.id
        session.add(r)
    session.add(OrderLineItem(order_id="t1", line_item_id="a", product_id="p1", product_name="Serum", quantity=1, sale_price=Decimal("50")))
    session.add(OrderLineItem(order_id="t1", line_item_id="b", product_id="p1", product_name="Serum", quantity=1, sale_price=Decimal("50")))
    session.add(OrderLineItem(order_id="t2", line_item_id="a", product_id="p2", product_name="Toner", quantity=1, sale_price=Decimal("50")))
    await session.commit()


def test_summarize_empty():
    s = metrics.summarize([])
    assert s.gmv == 0 and s.orders == 0 and s.aov == 0


async def test_live_uses_shop_timezone(session, shop):
    await seed(session, shop)
    m = await metrics.live(session, shop, now=NOW)
    assert m["local_date"] == "2026-12-02" and m["local_time"] == "10:00"
    assert m["today"]["gmv"] == 170.0 and m["today"]["orders"] == 3 and m["today"]["units"] == 4
    assert m["yesterday_same_time"]["gmv"] == 70.0
    assert m["yesterday_full"]["gmv"] == 100.0
    assert m["change_pct"]["gmv"] == round((170 - 70) / 70 * 100, 1)


async def test_live_net_gmv_excludes_cancelled(session, shop, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "gmv_include_cancelled", False)
    await seed(session, shop)
    m = await metrics.live(session, shop, now=NOW)
    assert m["today"]["gmv"] == 150.0 and m["today"]["orders"] == 2


async def test_hourly(session, shop):
    await seed(session, shop)
    h = await metrics.hourly(session, shop, now=NOW)
    hours = {x["hour"]: x for x in h["hours"]}
    assert hours[1]["gmv"] == 50.0 and hours[8]["gmv"] == 100.0 and hours[9]["gmv"] == 20.0
    assert hours[11]["gmv"] is None  # future hour
    assert hours[9]["prev_gmv"] == 70.0 and hours[23]["prev_cum_gmv"] == 100.0
    assert hours[10]["cum_gmv"] == 170.0


async def test_daily_prefers_official_for_closed_days(session, shop):
    await seed(session, shop)
    session.add(ShopDailyMetric(shop_pk=shop.id, date=date(2026, 12, 1), source="analytics_api", gmv=Decimal("105"), orders=2))
    await session.commit()
    d = await metrics.daily(session, shop, days=3, now=NOW)
    by = {p["date"]: p for p in d["days"]}
    assert by["2026-11-30"]["gmv"] == 500.0 and by["2026-11-30"]["source"] == "computed"
    assert by["2026-12-01"]["gmv"] == 105.0 and by["2026-12-01"]["source"] == "analytics_api"
    assert by["2026-12-01"]["computed_gmv"] == 100.0
    assert by["2026-12-01"]["computed_orders"] == 2
    assert by["2026-12-02"]["gmv"] == 170.0 and by["2026-12-02"]["source"] == "computed"
    assert d["history_start_date"] == "2026-11-30"


async def test_daily_can_return_yesterday_order_gmv(session, shop):
    await seed(session, shop)
    d = await metrics.daily(session, shop, days=1, end_date=date(2026, 12, 1), now=NOW)
    assert len(d["days"]) == 1
    assert d["days"][0]["date"] == "2026-12-01"
    assert d["days"][0]["computed_gmv"] == 100.0
    assert d["days"][0]["computed_orders"] == 2


async def test_orders_by_date_filters_and_summarizes_gmv(session, shop):
    await seed(session, shop)
    all_orders = await metrics.orders_by_date(session, shop, order_date=date(2026, 12, 2), now=NOW)
    assert all_orders["date"] == "2026-12-02"
    assert all_orders["count"] == 4
    assert all_orders["gmv_total"] == 170.0
    assert len(all_orders["orders"]) == 4
    serum_order = next(order for order in all_orders["orders"] if order["order_id"] == "t1")
    assert [item["product_name"] for item in serum_order["line_items"]] == ["Serum", "Serum"]
    assert "CANCELLED" in all_orders["statuses"]

    cancelled = await metrics.orders_by_date(
        session, shop, order_date=date(2026, 12, 2), status="CANCELLED", now=NOW
    )
    assert cancelled["count"] == 1
    assert cancelled["orders"][0]["status"] == "CANCELLED"
    assert cancelled["orders"][0]["gmv"] == 20
    assert cancelled["gmv_total"] == 20.0
    assert cancelled["status_filter"] == "CANCELLED"


async def test_top_products_and_recent(session, shop):
    await seed(session, shop)
    tp = await metrics.top_products(session, shop, now=NOW)
    assert [(p["product_id"], p["gmv"], p["units"]) for p in tp["products"]] == [("p1", 100.0, 2), ("p2", 50.0, 1)]
    ro = await metrics.recent_orders(session, shop, limit=2)
    assert [o["order_id"] for o in ro["orders"]] == ["t4", "t3"]


async def test_revision_summary_filters_period(session, shop, monkeypatch):
    monkeypatch.setattr(metrics, "utcnow", lambda: NOW)
    session.add_all([
        AnalyticsRevision(
            shop_pk=shop.id,
            date=date(2026, 12, 1),
            gmv=Decimal("100"),
            observed_at=NOW - timedelta(hours=6),
        ),
        AnalyticsRevision(
            shop_pk=shop.id,
            date=date(2026, 12, 1),
            gmv=Decimal("90"),
            observed_at=NOW - timedelta(hours=2),
        ),
        OrderRevision(
            shop_pk=shop.id,
            order_id="cancelled-1",
            previous_status="AWAITING_SHIPMENT",
            new_status="CANCELLED",
            previous_units=3,
            new_units=3,
            changed_fields=["status", "units"],
            observed_at=NOW - timedelta(hours=1),
        ),
    ])
    await session.commit()

    summary = await metrics.revision_summary(session, shop, "week")
    assert summary["available"] is True
    assert summary["analytics"]["revision_count"] == 2
    assert summary["analytics"]["days_changed"] == 1
    assert summary["analytics"]["average_stabilization_hours"] == 4.0
    assert summary["orders"]["cancelled_order_count"] == 1
    assert summary["orders"]["cancelled_units"] == 3
