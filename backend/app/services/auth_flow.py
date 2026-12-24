"""Seller authorization: build the authorize link, exchange the code, store tokens, discover shops.

Used by scripts/connect_shop.py now and by a future /api/auth/callback endpoint.
"""

import secrets
from urllib.parse import parse_qs, urlencode, urlparse

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import SellerAccount, Shop
from app.regions import region_defaults
from app.services import context, tokens
from app.tiktok import auth as tt_auth
from app.tiktok import endpoints
from app.tiktok.auth import TokenResult


def build_authorize_url(state: str | None = None) -> tuple[str, str]:
    """Seller authorization link. Uses AUTH_URL (full link from Partner Center) if set, else SERVICE_ID."""
    state = state or secrets.token_urlsafe(16)
    if settings.tiktok_auth_url:
        u = urlparse(settings.tiktok_auth_url.strip())
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        q["state"] = state
        return u._replace(query=urlencode(q)).geturl(), state
    if not settings.tiktok_service_id:
        raise RuntimeError("Set AUTH_URL (full authorization link) or TIKTOK_SERVICE_ID in .env")
    query = urlencode({"service_id": settings.tiktok_service_id, "state": state})
    return f"{settings.tiktok_authorize_url}?{query}", state


def callback_bind() -> tuple[int, str]:
    """(port, path) derived from REDIRECT_URI for the optional standalone callback server."""
    u = urlparse(settings.tiktok_redirect_uri or "http://localhost:8080/callback")
    return u.port or (443 if u.scheme == "https" else 80), u.path or "/callback"


def login_path() -> str:
    """Login route next to the callback: /callback -> /login, /tiktok/callback -> /tiktok/login.
    Lets the TikTok flow share an ngrok domain with other apps (e.g. Shopee) without route clashes."""
    _, path = callback_bind()
    prefix = path.rstrip("/").rsplit("/", 1)[0]
    return f"{prefix}/login"


def extract_code(text: str) -> str:
    """Accept either a bare code or the full redirect URL that contains ?code=..."""
    text = text.strip()
    if "code=" in text:
        qs = parse_qs(urlparse(text).query) or parse_qs(text.split("?", 1)[-1])
        if qs.get("code"):
            return qs["code"][0]
    return text


async def store_token(session: AsyncSession, tok: TokenResult) -> SellerAccount:
    account = (
        await session.execute(select(SellerAccount).where(SellerAccount.open_id == tok.open_id))
    ).scalar_one_or_none()
    if account is None:
        account = SellerAccount(open_id=tok.open_id)
        session.add(account)
    tokens.apply_token(account, tok)
    await session.commit()
    await session.refresh(account)
    return account


async def discover_shops(session: AsyncSession, account: SellerAccount) -> list[Shop]:
    client = context.get_client()
    raw_shops = await tokens.call_with_token(
        session, account, lambda token: endpoints.get_authorized_shops(client, token)
    )
    result: list[Shop] = []
    for s in raw_shops:
        shop_id = str(s.get("id"))
        shop = (await session.execute(select(Shop).where(Shop.shop_id == shop_id))).scalar_one_or_none()
        region = (s.get("region") or account.base_region or "").upper()
        currency, tz = region_defaults(region)
        if shop is None:
            shop = Shop(shop_id=shop_id, account_id=account.id, currency=currency, timezone=tz, is_active=True)
            session.add(shop)
        shop.account_id = account.id
        shop.cipher = s.get("cipher") or ""
        shop.name = s.get("name")
        shop.code = s.get("code")
        shop.region = region
        shop.seller_type = s.get("seller_type")
        result.append(shop)
    await session.commit()
    return result


async def connect_with_token_payload(session: AsyncSession, payload: dict) -> tuple[SellerAccount, list[Shop]]:
    """Import a raw token response, e.g. tokens.json written by the original Flask auth script."""
    tok = tt_auth.parse_token_response(payload)
    account = await store_token(session, tok)
    shops = await discover_shops(session, account)
    return account, shops


async def connect_with_code(session: AsyncSession, code: str) -> tuple[SellerAccount, list[Shop]]:
    if not (settings.tiktok_app_key and settings.tiktok_app_secret):
        raise RuntimeError("TIKTOK_APP_KEY / TIKTOK_APP_SECRET are not set in .env")
    tok = await tt_auth.get_token(
        context.get_http(),
        settings.tiktok_auth_base,
        settings.tiktok_app_key,
        settings.tiktok_app_secret,
        extract_code(code),
    )
    account = await store_token(session, tok)
    shops = await discover_shops(session, account)
    return account, shops
