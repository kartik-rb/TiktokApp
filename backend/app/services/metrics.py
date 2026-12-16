"""GMV / orders / AOV aggregation in the shop's local timezone. See docs/06-gmv-definition.md."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import as_utc, utcnow
from app.models import Order, OrderLineItem, Shop, ShopDailyMetric


@dataclass(frozen=True)
class Row:
    order_id: str
    ts: datetime  # UTC
    amount: Decimal
    units: int
    buyer: str | None


@dataclass
class Summary:
    gmv: Decimal
    orders: int
    units: int
    buyers: int

    @property
    def aov(self) -> Decimal:
        return (self.gmv / self.orders) if self.orders else Decimal(0)

    def as_dict(self) -> dict[str, Any]:
        return {
            "gmv": float(self.gmv),
            "orders": self.orders,
            "units": self.units,
            "buyers": self.buyers,
            "aov": float(round(self.aov, 2)),
        }


def summarize(rows: list[Row]) -> Summary:
    return Summary(
        gmv=sum((r.amount for r in rows), Decimal(0)),
        orders=len(rows),
        units=sum(r.units for r in rows),
        buyers=len({r.buyer for r in rows if r.buyer}),
    )


def pct_change(cur: float, prev: float) -> float | None:
    return None if not prev else round((cur - prev) / prev * 100, 1)


def day_bounds(d: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    start = datetime.combine(d, time.min, tzinfo=tz)
    end = datetime.combine(d + timedelta(days=1), time.min, tzinfo=tz)
    return as_utc(start), as_utc(end)


def _time_expr():
    if settings.gmv_time_basis == "paid":
        return func.coalesce(Order.paid_time, Order.create_time)
    return Order.create_time


def _status_conditions() -> list:
    conds = [Order.status != "UNPAID"]
    if not settings.gmv_include_cancelled:
        conds.append(Order.status != "CANCELLED")
    return conds


async def load_rows(session: AsyncSession, shop_pk: int, start: datetime, end: datetime) -> list[Row]:
    t = _time_expr()
    amount = getattr(Order, settings.gmv_amount_field)
    q = select(Order.order_id, t.label("ts"), amount, Order.units, Order.buyer_user_id).where(
        Order.shop_pk == shop_pk, t >= start, t < end, *_status_conditions()
    )
    res = await session.execute(q)
    return [
        Row(order_id=oid, ts=as_utc(ts), amount=Decimal(a or 0), units=u or 0, buyer=b)
        for oid, ts, a, u, b in res.all()
    ]


async def live(session: AsyncSession, shop: Shop, now: datetime | None = None) -> dict[str, Any]:
    tz = ZoneInfo(shop.timezone)
    now = as_utc(now or utcnow())
    today = now.astimezone(tz).date()
    t_start, _ = day_bounds(today, tz)
    y_start, _ = day_bounds(today - timedelta(days=1), tz)
    y_same_time = y_start + (now - t_start)

    rows = await load_rows(session, shop.id, y_start, now + timedelta(seconds=1))
    today_s = summarize([r for r in rows if r.ts >= t_start])
    ysame_s = summarize([r for r in rows if y_start <= r.ts < y_same_time])
    yfull_s = summarize([r for r in rows if y_start <= r.ts < t_start])
    last_order = max((r.ts for r in rows if r.ts >= t_start), default=None)

    td, yd = today_s.as_dict(), ysame_s.as_dict()
    return {
        "shop_id": shop.id,
        "currency": shop.currency,
        "timezone": shop.timezone,
        "local_date": today.isoformat(),
        "local_time": now.astimezone(tz).strftime("%H:%M"),
        "today": td,
        "yesterday_same_time": yd,
        "yesterday_full": yfull_s.as_dict(),
        "change_pct": {k: pct_change(td[k], yd[k]) for k in ("gmv", "orders", "units", "aov", "buyers")},
        "last_order_at": last_order.isoformat() if last_order else None,
        "last_sync_at": as_utc(shop.last_order_sync_at).isoformat() if shop.last_order_sync_at else None,
        "gmv_definition": {
            "amount_field": settings.gmv_amount_field,
            "time_basis": settings.gmv_time_basis,
            "include_cancelled": settings.gmv_include_cancelled,
        },
    }


async def hourly(session: AsyncSession, shop: Shop, d: date | None = None, now: datetime | None = None) -> dict[str, Any]:
    tz = ZoneInfo(shop.timezone)
    now = as_utc(now or utcnow())
    today = now.astimezone(tz).date()
    d = d or today
    prev = d - timedelta(days=1)
    p_start, _ = day_bounds(prev, tz)
    _, d_end = day_bounds(d, tz)
    rows = await load_rows(session, shop.id, p_start, d_end)

    buckets: dict[tuple[date, int], Decimal] = defaultdict(Decimal)
    counts: dict[tuple[date, int], int] = defaultdict(int)
    for r in rows:
        local = r.ts.astimezone(tz)
        buckets[(local.date(), local.hour)] += r.amount
        counts[(local.date(), local.hour)] += 1

    current_hour = now.astimezone(tz).hour if d == today else 23
    out, cum_d, cum_p = [], Decimal(0), Decimal(0)
    for h in range(24):
        cum_p += buckets[(prev, h)]
        future = d == today and h > current_hour
        if not future:
            cum_d += buckets[(d, h)]
        out.append(
            {
                "hour": h,
                "gmv": None if future else float(buckets[(d, h)]),
                "orders": None if future else counts[(d, h)],
                "cum_gmv": None if future else float(cum_d),
                "prev_gmv": float(buckets[(prev, h)]),
                "prev_orders": counts[(prev, h)],
                "prev_cum_gmv": float(cum_p),
            }
        )
    return {"date": d.isoformat(), "prev_date": prev.isoformat(), "currency": shop.currency, "hours": out}


async def daily(session: AsyncSession, shop: Shop, days: int = 30, now: datetime | None = None) -> dict[str, Any]:
    tz = ZoneInfo(shop.timezone)
    now = as_utc(now or utcnow())
    today = now.astimezone(tz).date()
    first = today - timedelta(days=days - 1)
    start, _ = day_bounds(first, tz)
    rows = await load_rows(session, shop.id, start, now + timedelta(seconds=1))

    per_day: dict[date, list[Row]] = defaultdict(list)
    for r in rows:
        per_day[r.ts.astimezone(tz).date()].append(r)

    official = {
        m.date: m
        for m in (
            await session.execute(
                select(ShopDailyMetric).where(
                    ShopDailyMetric.shop_pk == shop.id,
                    ShopDailyMetric.source == "analytics_api",
                    ShopDailyMetric.date >= first,
                    ShopDailyMetric.date <= today,
                )
            )
        ).scalars()
    }

    points = []
    for i in range(days):
        d = first + timedelta(days=i)
        comp = summarize(per_day.get(d, []))
        off = official.get(d)
        use_official = off is not None and off.gmv is not None and d < today
        points.append(
            {
                "date": d.isoformat(),
                "gmv": float(off.gmv) if use_official else float(comp.gmv),
                "orders": (off.orders if use_official and off.orders is not None else comp.orders),
                "units": (off.units if use_official and off.units is not None else comp.units),
                "source": "analytics_api" if use_official else "computed",
                "computed_gmv": float(comp.gmv),
                "official_gmv": float(off.gmv) if off is not None and off.gmv is not None else None,
            }
        )
    return {"currency": shop.currency, "days": points}


async def top_products(session: AsyncSession, shop: Shop, d: date | None = None, limit: int = 10, now: datetime | None = None) -> dict[str, Any]:
    tz = ZoneInfo(shop.timezone)
    now = as_utc(now or utcnow())
    d = d or now.astimezone(tz).date()
    start, end = day_bounds(d, tz)
    t = _time_expr()
    q = (
        select(OrderLineItem.product_id, OrderLineItem.product_name, OrderLineItem.quantity, OrderLineItem.sale_price, Order.order_id)
        .join(Order, Order.order_id == OrderLineItem.order_id)
        .where(Order.shop_pk == shop.id, t >= start, t < end, *_status_conditions())
    )
    agg: dict[str, dict[str, Any]] = {}
    for pid, name, qty, price, oid in (await session.execute(q)).all():
        key = pid or name or "unknown"
        a = agg.setdefault(key, {"product_id": pid, "product_name": name, "units": 0, "gmv": Decimal(0), "orders": set()})
        a["units"] += qty or 1
        a["gmv"] += Decimal(price or 0) * (qty or 1)
        a["orders"].add(oid)
    items = sorted(agg.values(), key=lambda a: a["gmv"], reverse=True)[:limit]
    return {
        "date": d.isoformat(),
        "currency": shop.currency,
        "products": [
            {**{k: v for k, v in a.items() if k not in ("gmv", "orders")}, "gmv": float(a["gmv"]), "orders": len(a["orders"])}
            for a in items
        ],
    }


async def recent_orders(session: AsyncSession, shop: Shop, limit: int = 20) -> dict[str, Any]:
    orders = (
        await session.execute(
            select(Order).where(Order.shop_pk == shop.id).order_by(Order.create_time.desc()).limit(limit)
        )
    ).scalars().all()
    ids = [o.order_id for o in orders]
    names: dict[str, list[str]] = defaultdict(list)
    if ids:
        for oid, pname in (
            await session.execute(select(OrderLineItem.order_id, OrderLineItem.product_name).where(OrderLineItem.order_id.in_(ids)))
        ).all():
            if pname and pname not in names[oid]:
                names[oid].append(pname)
    return {
        "currency": shop.currency,
        "orders": [
            {
                "order_id": o.order_id,
                "status": o.status,
                "create_time": as_utc(o.create_time).isoformat(),
                "paid_time": as_utc(o.paid_time).isoformat() if o.paid_time else None,
                "total_amount": float(o.total_amount or 0),
                "currency": o.currency or shop.currency,
                "units": o.units,
                "products": names.get(o.order_id, []),
            }
            for o in orders
        ],
    }
