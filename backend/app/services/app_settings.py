"""Runtime settings stored in the app_settings table."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app import db
from app.config import settings
from app.models import AppSetting

ORDER_SYNC_KEY = "order_sync_interval_seconds"


async def get_value(session: AsyncSession, key: str, default: Any = None) -> Any:
    row = await session.get(AppSetting, key)
    return default if row is None else row.value


async def set_value(session: AsyncSession, key: str, value: Any) -> None:
    row = await session.get(AppSetting, key)
    if row is None:
        session.add(AppSetting(key=key, value=value))
    else:
        row.value = value
    await session.commit()


async def order_sync_interval(session: AsyncSession) -> int:
    return int(await get_value(session, ORDER_SYNC_KEY, settings.order_sync_interval_seconds))


async def load_order_sync_interval() -> int:
    """Read the stored interval at startup; fall back to .env if the table isn't there yet."""
    try:
        async with db.SessionLocal() as s:
            return await order_sync_interval(s)
    except Exception:  # noqa: BLE001 - e.g. migration not applied yet
        return settings.order_sync_interval_seconds
