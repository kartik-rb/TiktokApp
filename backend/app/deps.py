import hmac

from fastapi import Depends, Header, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import get_session
from app.models import Shop, User
from app.services import auth as auth_service


def extract_bearer(authorization: str | None) -> str:
    if not authorization:
        return ""
    if authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return authorization.strip()


async def get_current_user(
    authorization: str | None = Header(default=None),
    session: AsyncSession = Depends(get_session),
) -> User:
    token = extract_bearer(authorization)
    user = await auth_service.get_user_by_token(session, token)
    if user is None:
        raise HTTPException(status_code=401, detail="invalid or missing session token")
    return user


async def require_admin(
    authorization: str | None = Header(default=None),
    session: AsyncSession = Depends(get_session),
) -> None:
    """Allow a valid user session token, matching ADMIN_TOKEN, or open access only when neither is configured."""
    token = extract_bearer(authorization)
    if token:
        if settings.admin_token and hmac.compare_digest(token, settings.admin_token):
            return
        if await auth_service.get_user_by_token(session, token) is not None:
            return
    if not settings.admin_token and not await auth_service.has_any_user(session):
        return
    raise HTTPException(status_code=401, detail="authentication required")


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
