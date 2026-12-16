from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.deps import require_admin, resolve_shop
from app.models import Shop
from app.services import metrics

router = APIRouter(prefix="/api", tags=["metrics"], dependencies=[Depends(require_admin)])


@router.get("/metrics/live")
async def live(shop: Shop = Depends(resolve_shop), session: AsyncSession = Depends(get_session)):
    return await metrics.live(session, shop)


@router.get("/metrics/hourly")
async def hourly(
    date: date | None = None,
    shop: Shop = Depends(resolve_shop),
    session: AsyncSession = Depends(get_session),
):
    return await metrics.hourly(session, shop, date)


@router.get("/metrics/daily")
async def daily(
    days: int = Query(default=30, ge=1, le=180),
    end_date: date | None = None,
    shop: Shop = Depends(resolve_shop),
    session: AsyncSession = Depends(get_session),
):
    return await metrics.daily(session, shop, days, end_date)


@router.get("/products/top")
async def top_products(
    date: date | None = None,
    limit: int = Query(default=10, ge=1, le=100),
    shop: Shop = Depends(resolve_shop),
    session: AsyncSession = Depends(get_session),
):
    return await metrics.top_products(session, shop, date, limit)


@router.get("/orders/recent")
async def recent_orders(
    limit: int = Query(default=20, ge=1, le=200),
    shop: Shop = Depends(resolve_shop),
    session: AsyncSession = Depends(get_session),
):
    return await metrics.recent_orders(session, shop, limit)


@router.get("/orders/by-date")
async def orders_by_date(
    order_date: date | None = Query(default=None, alias="date"),
    status: str | None = Query(default=None, min_length=1, max_length=32),
    shop: Shop = Depends(resolve_shop),
    session: AsyncSession = Depends(get_session),
):
    return await metrics.orders_by_date(session, shop, order_date, status)


@router.get("/revisions/summary")
async def revision_summary(
    period: str = Query(default="month", pattern="^(week|month|3_months|6_months)$"),
    shop: Shop = Depends(resolve_shop),
    session: AsyncSession = Depends(get_session),
):
    return await metrics.revision_summary(session, shop, period)
