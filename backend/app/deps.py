import hmac

from fastapi import Depends, Header, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import get_session
from app.models import Shop


async def require_admin(authorization: str | None = Header(default=None)) -> None:
    """Bearer ADMIN_TOKEN. Disabled when ADMIN_TOKEN is empty (local dev only)."""
    if not settings.admin_token:
        return
    token = (authorization or "").removeprefix("Bearer ").strip()
    if not hmac.compare_digest(token, settings.admin_token):
        raise HTTPException(status_code=401, detail="invalid or missing admin token")


async def resolve_shop(
    shop_id: int | None = Query(default=None, description="Internal shop id; defaults to the first active shop"),
    session: AsyncSession = Depends(get_session),
) -> Shop:
    if shop_id is not None:
        shop = await session.get(Shop, shop_id)
    else:
        shop = (
            await session.execute(select(Shop).where(Shop.is_active.is_(True)).order_by(Shop.id).limit(1))
        ).scalar_one_or_none()
    if shop is None:
        raise HTTPException(status_code=404, detail="no shop found; connect one with scripts/connect_shop.py")
    return shop
