from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app import scheduler
from app.db import get_session
from app.deps import require_admin
from app.services import app_settings

router = APIRouter(prefix="/api/settings", tags=["settings"], dependencies=[Depends(require_admin)])


class SyncSettings(BaseModel):
    order_sync_interval_seconds: int


class ApiToggles(BaseModel):
    orders: bool | None = None
    analytics: bool | None = None
    token_refresh: bool | None = None


async def _current(session: AsyncSession) -> dict:
    nxt = scheduler.next_order_sync()
    return {
        "order_sync_interval_seconds": await app_settings.order_sync_interval(session),
        "min_seconds": scheduler.MIN_ORDER_SYNC_SECONDS,
        "max_seconds": scheduler.MAX_ORDER_SYNC_SECONDS,
        "next_run_at": nxt.isoformat() if nxt else None,
        "scheduler_running": nxt is not None,
        "apis": await app_settings.enabled_apis(session),
    }


@router.get("/sync")
async def get_sync_settings(session: AsyncSession = Depends(get_session)):
    return await _current(session)


@router.put("/sync")
async def update_sync_settings(body: SyncSettings, session: AsyncSession = Depends(get_session)):
    secs = body.order_sync_interval_seconds
    if not scheduler.MIN_ORDER_SYNC_SECONDS <= secs <= scheduler.MAX_ORDER_SYNC_SECONDS:
        raise HTTPException(
            422, f"interval must be between {scheduler.MIN_ORDER_SYNC_SECONDS} and {scheduler.MAX_ORDER_SYNC_SECONDS} seconds"
        )
    await app_settings.set_value(session, app_settings.ORDER_SYNC_KEY, secs)
    scheduler.set_order_sync_interval(secs)
    return await _current(session)


@router.put("/apis")
async def update_api_toggles(body: ApiToggles, session: AsyncSession = Depends(get_session)):
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    await app_settings.set_enabled_apis(session, updates)
    return await _current(session)
