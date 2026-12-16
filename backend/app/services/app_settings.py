"""Runtime settings stored in the app_settings table."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app import db
from app.config import settings
from app.models import AppSetting

ORDER_SYNC_KEY = "order_sync_interval_seconds"
SYNC_APIS_KEY = "enabled_sync_apis"
DEFAULT_SYNC_APIS: dict[str, bool] = {
    "orders": True,
    "analytics": True,
    "token_refresh": True,
}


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


async def enabled_apis(session: AsyncSession) -> dict[str, bool]:
    raw = await get_value(session, SYNC_APIS_KEY, {})
    saved = raw if isinstance(raw, dict) else {}
    return {k: bool(saved.get(k, default)) for k, default in DEFAULT_SYNC_APIS.items()}


async def set_enabled_apis(session: AsyncSession, updates: dict[str, bool]) -> dict[str, bool]:
    current = await enabled_apis(session)
    for k in DEFAULT_SYNC_APIS:
        if k in updates and updates[k] is not None:
            current[k] = bool(updates[k])
    await set_value(session, SYNC_APIS_KEY, current)
    return current


async def is_api_enabled(api_name: str) -> bool:
    """Check whether a sync API is enabled in app_settings; default to True if not yet set."""
    default = DEFAULT_SYNC_APIS.get(api_name, True)
    try:
        async with db.SessionLocal() as s:
            return (await enabled_apis(s)).get(api_name, default)
    except Exception:  # noqa: BLE001
        return default
