"""Order / analytics sync and webhook processing."""

import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import db
from app.config import settings
from app.db import as_utc, upsert_insert, utcnow
from app.models import (
    AnalyticsRevision,
    Order,
    OrderLineItem,
    OrderRevision,
    SellerAccount,
    Shop,
    ShopDailyMetric,
    SyncRun,
    WebhookEvent,
)
from app.services import app_settings, context, tokens
from app.tiktok import endpoints
from app.tiktok.client import TikTokAPIError
from app.tiktok.webhook import ORDER_STATUS_CHANGE

log = logging.getLogger("sync")


# ---------------------------------------------------------------- parsing

def _ts(v: Any) -> datetime | None:
    if v in (None, "", 0, "0"):
        return None
    return datetime.fromtimestamp(int(v), tz=timezone.utc)


def _money(v: Any) -> Decimal | None:
    if v in (None, ""):
        return None
    try:
        return Decimal(str(v))
    except InvalidOperation:
        return None


def parse_order(o: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    payment = o.get("payment") or {}
    line_items = o.get("line_items") or []
    order_id = str(o["id"])
    items = []
    for idx, li in enumerate(line_items):
        qty = int(li.get("quantity") or 1)
        items.append(
            {
                "order_id": order_id,
                "line_item_id": str(li.get("id") or idx),
                "product_id": str(li["product_id"]) if li.get("product_id") else None,
                "sku_id": str(li["sku_id"]) if li.get("sku_id") else None,
                "product_name": li.get("product_name"),
                "sku_name": li.get("sku_name"),
                "quantity": qty,
                "sale_price": _money(li.get("sale_price")),
                "currency": li.get("currency") or payment.get("currency"),
            }
        )
    row = {
        "order_id": order_id,
        "status": o.get("status") or "UNKNOWN",
        "create_time": _ts(o.get("create_time")) or utcnow(),
        "paid_time": _ts(o.get("paid_time")),
        "update_time": _ts(o.get("update_time")),
        "currency": payment.get("currency"),
        "total_amount": _money(payment.get("total_amount")),
        "sub_total": _money(payment.get("sub_total")),
        "shipping_fee": _money(payment.get("shipping_fee")),
        "seller_discount": _money(payment.get("seller_discount")),
        "platform_discount": _money(payment.get("platform_discount")),
        "original_total_product_price": _money(payment.get("original_total_product_price")),
        "buyer_user_id": str(o["user_id"]) if o.get("user_id") else None,
        "buyer_region": (o.get("recipient_address") or {}).get("region_code"),
        "units": sum(i["quantity"] for i in items),
        "raw": o,
        "synced_at": utcnow(),
    }
    return row, items


async def upsert_orders(session: AsyncSession, shop: Shop, orders: list[dict[str, Any]]) -> int:
    """Insert new orders and update changed ones. Returns how many were new or changed; orders whose
    API data is unchanged are skipped (the sync overlap window re-fetches them often)."""
    if not orders:
        return 0
    by_id: dict[str, tuple[dict, list[dict]]] = {}
    for o in orders:
        row, items = parse_order(o)
        row["shop_pk"] = shop.id
        by_id[row["order_id"]] = (row, items)

    existing = {
        oid: {
            "update_time": as_utc(ut),
            "status": st,
            "raw": raw,
            "total_amount": total,
            "units": units,
            "paid_time": as_utc(paid),
        }
        for oid, ut, st, raw, total, units, paid in (
            await session.execute(
                select(
                    Order.order_id,
                    Order.update_time,
                    Order.status,
                    Order.raw,
                    Order.total_amount,
                    Order.units,
                    Order.paid_time,
                ).where(Order.order_id.in_(list(by_id)))
            )
        ).all()
    }
    by_id = {
        oid: v for oid, v in by_id.items()
        if existing.get(oid) != {
            "update_time": v[0]["update_time"],
            "status": v[0]["status"],
            "raw": v[0]["raw"],
            "total_amount": v[0]["total_amount"],
            "units": v[0]["units"],
            "paid_time": v[0]["paid_time"],
        }
        or v[0]["update_time"] is None
    }
    if not by_id:
        return 0
    rows = [r for r, _ in by_id.values()]
    items = [i for _, its in by_id.values() for i in its]

    stmt = upsert_insert(session, Order.__table__).values(rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["order_id"],
        set_={c: stmt.excluded[c] for c in rows[0] if c != "order_id"},
    )
    await session.execute(stmt)
    ids = list(by_id)
    revisions = []
    for oid in ids:
        previous = existing.get(oid)
        incoming = by_id[oid][0]
        if previous is None:
            continue
        fields = []
        comparisons = (
            ("status", "status"),
            ("total_amount", "total_amount"),
            ("units", "units"),
            ("paid_time", "paid_time"),
            ("update_time", "update_time"),
            ("raw", "raw"),
        )
        for field, key in comparisons:
            if previous[field] != incoming[key]:
                fields.append(field)
        if fields:
            revisions.append(
                OrderRevision(
                    shop_pk=shop.id,
                    order_id=oid,
                    previous_status=previous["status"],
                    new_status=incoming["status"],
                    previous_total_amount=previous["total_amount"],
                    new_total_amount=incoming["total_amount"],
                    previous_units=previous["units"],
                    new_units=incoming["units"],
                    previous_paid_time=previous["paid_time"],
                    new_paid_time=incoming["paid_time"],
                    changed_fields=fields,
                    observed_at=utcnow(),
                )
            )
    if revisions:
        session.add_all(revisions)

    await session.execute(delete(OrderLineItem).where(OrderLineItem.order_id.in_(ids)))
    if items:
        await session.execute(insert(OrderLineItem), items)
    return len(rows)


# ---------------------------------------------------------------- run tracking

@asynccontextmanager
async def track_run(job: str, shop_pk: int | None = None, log_empty: bool = True):
    """Record a job run in sync_runs. With log_empty=False, successful runs that touched nothing are not
    stored (the order sync runs every few seconds and would otherwise flood the table)."""
    started = utcnow()
    state: dict[str, Any] = {"items": 0}
    status, error = "ok", None
    run_id: int | None = None
    if log_empty:
        # Long jobs (backfill, analytics) show up as "running" right away instead of only when they finish.
        async with db.SessionLocal() as s:
            run = SyncRun(job=job, shop_pk=shop_pk, started_at=started, status="running")
            s.add(run)
            await s.commit()
            run_id = run.id
    try:
        yield state
    except Exception as exc:  # noqa: BLE001
        status, error = "error", f"{type(exc).__name__}: {exc}"
        raise
    finally:
        if run_id is not None or status != "ok" or state["items"]:
            async with db.SessionLocal() as s:
                run = await s.get(SyncRun, run_id) if run_id is not None else None
                if run is None:
                    run = SyncRun(job=job, shop_pk=shop_pk, started_at=started)
                    s.add(run)
                run.finished_at, run.status, run.error, run.items = utcnow(), status, error, state["items"]
                await s.commit()


SYNC_RUN_RETENTION = timedelta(days=7)


async def prune_sync_runs() -> int:
    async with db.SessionLocal() as s:
        res = await s.execute(delete(SyncRun).where(SyncRun.started_at < utcnow() - SYNC_RUN_RETENTION))
        await s.commit()
        return res.rowcount or 0


# ---------------------------------------------------------------- orders

async def _sync_orders(
    session: AsyncSession, shop: Shop, filters: dict[str, Any], sort_field: str, progress: str | None = None
) -> int:
    client = context.get_client()

    async def run(token: str) -> int:
        n, next_log = 0, 1000
        async for page in endpoints.iter_orders(client, token, shop.cipher, filters=filters, sort_field=sort_field):
            n += await upsert_orders(session, shop, page)
            await session.commit()
            if progress and n >= next_log:
                log.info("shop %s %s: %d orders so far", shop.shop_id, progress, n)
                next_log += 1000
        return n

    return await tokens.call_with_token(session, shop.account, run)


# Shops whose backfill is in progress. The frequent order sync skips them, so one new shop's
# 30-day backfill doesn't hold up live updates for every other shop (or run twice in parallel).
_backfilling: set[int] = set()


async def backfill_shop(session: AsyncSession, shop: Shop, days: int | None = None) -> int:
    days = days or settings.backfill_days
    started = utcnow()
    since = started - timedelta(days=days)
    log.info("shop %s (%s) backfill %dd started", shop.shop_id, shop.name, days)
    _backfilling.add(shop.id)
    try:
        n = await _sync_orders(
            session,
            shop,
            {"create_time_ge": int(since.timestamp()), "create_time_lt": int(started.timestamp()) + 1},
            sort_field="create_time",
            progress=f"backfill {days}d",
        )
    finally:
        _backfilling.discard(shop.id)
    last = as_utc(shop.last_order_sync_at)
    if last is None or last < started:
        shop.last_order_sync_at = started
    await session.commit()
    log.info("shop %s backfill %dd done: %d orders", shop.shop_id, days, n)
    return n


async def incremental_sync_shop(session: AsyncSession, shop: Shop) -> int:
    last = as_utc(shop.last_order_sync_at)
    if last is None:
        return await backfill_shop(session, shop)
    started = utcnow()
    since = last - timedelta(seconds=settings.sync_overlap_seconds)
    n = await _sync_orders(session, shop, {"update_time_ge": int(since.timestamp())}, sort_field="update_time")
    shop.last_order_sync_at = started
    await session.commit()
    (log.info if n else log.debug)("shop %s incremental: %d orders updated", shop.shop_id, n)
    return n


# ---------------------------------------------------------------- analytics

def _amount(v: Any) -> tuple[Decimal | None, str | None]:
    if v is None:
        return None, None
    if isinstance(v, dict):
        return _money(v.get("amount")), v.get("currency")
    if isinstance(v, list):
        vals = [_amount(x) for x in v]
        nums = [a for a, _ in vals if a is not None]
        return (sum(nums, Decimal(0)) if nums else None), next((c for _, c in vals if c), None)
    return _money(v), None


def _int(v: Any) -> int | None:
    if isinstance(v, dict):
        v = v.get("amount") or v.get("value")
    try:
        return int(Decimal(str(v))) if v not in (None, "") else None
    except InvalidOperation:
        return None


def parse_performance(data: dict[str, Any]) -> list[dict[str, Any]]:
    perf = data.get("performance") or data
    out = []
    for it in perf.get("intervals") or []:
        start = it.get("start_date")
        if not start:
            continue
        gmv, cur = _amount(it.get("gmv"))
        out.append(
            {
                "date": date.fromisoformat(str(start)[:10]),
                "gmv": gmv,
                "currency": cur,
                "orders": _int(it.get("orders") if it.get("orders") is not None else it.get("sku_orders")),
                "units": _int(it.get("units_sold")),
                "buyers": _int(it.get("buyers")),
                "raw": it,
            }
        )
    return out


async def sync_analytics_shop(session: AsyncSession, shop: Shop, days: int = 30) -> int:
    client = context.get_client()
    today = utcnow().astimezone(ZoneInfo(shop.timezone)).date()
    start = today - timedelta(days=days)

    data = await tokens.call_with_token(
        session,
        shop.account,
        lambda token: endpoints.get_shop_performance(
            client,
            token,
            shop.cipher,
            version=settings.tiktok_analytics_version,
            start_date=start,
            end_date_exclusive=today + timedelta(days=1),
        ),
    )
    points = parse_performance(data)
    freeze_cutoff = (
        today - timedelta(days=settings.analytics_freeze_after_days)
        if settings.analytics_freeze_after_days > 0
        else None
    )
    existing_dates = set()
    if freeze_cutoff is not None:
        existing_dates = set(
            (
                await session.execute(
                    select(ShopDailyMetric.date).where(
                        ShopDailyMetric.shop_pk == shop.id,
                        ShopDailyMetric.source == "analytics_api",
                        ShopDailyMetric.date <= freeze_cutoff,
                    )
                )
            ).scalars()
        )

    stored = 0
    for p in points:
        if freeze_cutoff is not None and p["date"] <= freeze_cutoff and p["date"] in existing_dates:
            continue
        previous_revision = (
            await session.execute(
                select(AnalyticsRevision)
                .where(
                    AnalyticsRevision.shop_pk == shop.id,
                    AnalyticsRevision.date == p["date"],
                )
                .order_by(AnalyticsRevision.observed_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        revision_changed = previous_revision is None or any(
            (
                previous_revision.gmv != p["gmv"],
                previous_revision.orders != p["orders"],
                previous_revision.units != p["units"],
                previous_revision.buyers != p["buyers"],
                previous_revision.currency != (p["currency"] or shop.currency),
            )
        )
        if revision_changed:
            session.add(
                AnalyticsRevision(
                    shop_pk=shop.id,
                    date=p["date"],
                    gmv=p["gmv"],
                    orders=p["orders"],
                    units=p["units"],
                    buyers=p["buyers"],
                    currency=p["currency"] or shop.currency,
                    raw=p["raw"],
                    observed_at=utcnow(),
                )
            )
        stmt = upsert_insert(session, ShopDailyMetric.__table__).values(
            shop_pk=shop.id,
            source="analytics_api",
            synced_at=utcnow(),
            **{**p, "currency": p["currency"] or shop.currency},
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=["shop_pk", "date", "source"],
            set_={
                c: stmt.excluded[c]
                for c in ("gmv", "orders", "units", "buyers", "currency", "raw", "synced_at")
            },
        )
        await session.execute(stmt)
        stored += 1
    shop.last_analytics_sync_at = utcnow()
    await session.commit()
    return stored


# ---------------------------------------------------------------- webhooks

async def process_webhook_event(event_id: int) -> None:
    async with db.SessionLocal() as session:
        event = await session.get(WebhookEvent, event_id)
        if event is None or event.processed_at is not None:
            return
        try:
            if event.type == ORDER_STATUS_CHANGE:
                order_id = str((event.payload.get("data") or {}).get("order_id") or "")
                shop = (
                    await session.execute(select(Shop).where(Shop.shop_id == str(event.shop_id)))
                ).scalar_one_or_none()
                if shop and order_id:
                    client = context.get_client()
                    orders = await tokens.call_with_token(
                        session,
                        shop.account,
                        lambda token: endpoints.get_order_detail(client, token, shop.cipher, [order_id]),
                    )
                    await upsert_orders(session, shop, orders)
                elif not shop:
                    event.error = f"unknown shop_id {event.shop_id}"
            event.processed_at = utcnow()
        except Exception as exc:  # noqa: BLE001
            log.exception("webhook event %s failed", event_id)
            event.error = f"{type(exc).__name__}: {exc}"
        await session.commit()


# ---------------------------------------------------------------- jobs (all shops)

async def _active_shop_ids() -> list[int]:
    async with db.SessionLocal() as s:
        q = (
            select(Shop.id)
            .join(SellerAccount, Shop.account_id == SellerAccount.id)
            .where(Shop.is_active.is_(True), SellerAccount.status == "active")
        )
        return list((await s.execute(q)).scalars())


async def run_backfill(shop_pk: int) -> None:
    """Backfill one shop as its own tracked job (shows as 'backfill … running' on the Accounts page)."""
    try:
        async with track_run("backfill", shop_pk) as state, db.SessionLocal() as session:
            state["items"] = await backfill_shop(session, await session.get(Shop, shop_pk))
    except Exception:  # noqa: BLE001 - recorded in sync_runs
        log.exception("backfill failed for shop %s", shop_pk)
    finally:
        _backfilling.discard(shop_pk)


_background: set[asyncio.Task] = set()


async def run_order_sync_all() -> None:
    if not await app_settings.is_api_enabled("orders"):
        return
    for shop_pk in await _active_shop_ids():
        if shop_pk in _backfilling:
            continue
        try:
            async with track_run("order_sync", shop_pk, log_empty=False) as state, db.SessionLocal() as session:
                shop = await session.get(Shop, shop_pk)
                if shop.last_order_sync_at is None:
                    # Never synced: backfill in the background so the other shops keep updating live.
                    _backfilling.add(shop_pk)
                    task = asyncio.create_task(run_backfill(shop_pk))
                    _background.add(task)
                    task.add_done_callback(_background.discard)
                    continue
                state["items"] = await incremental_sync_shop(session, shop)
        except TikTokAPIError as exc:  # expected API failures: one line, no traceback (runs every few seconds)
            log.error("order sync failed for shop %s: %s", shop_pk, exc)
        except Exception:  # noqa: BLE001
            log.exception("order sync failed for shop %s", shop_pk)


async def run_analytics_sync_all() -> None:
    if not await app_settings.is_api_enabled("analytics"):
        return
    for shop_pk in await _active_shop_ids():
        try:
            async with track_run("analytics_sync", shop_pk) as state, db.SessionLocal() as session:
                shop = await session.get(Shop, shop_pk)
                state["items"] = await sync_analytics_shop(session, shop)
        except TikTokAPIError as exc:
            hint = " (app lacks the Data/Analytics scope - see docs/02)" if exc.is_scope_error else ""
            log.warning("analytics sync failed for shop %s: [%s] %s%s", shop_pk, exc.code, exc.message[:80], hint)
        except Exception:  # noqa: BLE001
            log.exception("analytics sync failed for shop %s", shop_pk)


async def run_token_refresh_all() -> None:
    if not await app_settings.is_api_enabled("token_refresh"):
        return
    async with db.SessionLocal() as session:
        accounts = (await session.execute(select(SellerAccount).where(SellerAccount.status == "active"))).scalars()
        for account in list(accounts):
            expires = as_utc(account.access_expires_at)
            if expires is None or expires - utcnow() < tokens.JOB_REFRESH_WINDOW:
                try:
                    async with track_run("token_refresh") as state:
                        await tokens.refresh_account(session, account)
                        state["items"] = 1
                except Exception:  # noqa: BLE001
                    log.exception("token refresh failed for account %s", account.id)
