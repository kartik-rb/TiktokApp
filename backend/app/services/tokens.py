"""Token encryption, storage and refresh for seller accounts."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import TypeVar

from cryptography.fernet import Fernet
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import as_utc, utcnow
from app.models import SellerAccount
from app.services import context
from app.tiktok import auth as tt_auth
from app.tiktok.auth import TokenResult
from app.tiktok.client import TikTokAPIError

log = logging.getLogger("tokens")
T = TypeVar("T")

# Refresh on use if the token expires within this window; the scheduled job uses a wider one.
ON_USE_REFRESH_WINDOW = timedelta(minutes=10)
JOB_REFRESH_WINDOW = timedelta(hours=24)

_locks: dict[int, asyncio.Lock] = {}


def _fernet() -> Fernet:
    if not settings.fernet_key:
        raise RuntimeError(
            "FERNET_KEY is not set. Generate one with:\n"
            '  python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"\n'
            "and put it in .env"
        )
    return Fernet(settings.fernet_key.encode())


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    return _fernet().decrypt(value.encode()).decode()


def apply_token(account: SellerAccount, tok: TokenResult) -> None:
    account.access_token_enc = encrypt(tok.access_token)
    account.access_expires_at = tok.access_expires_at
    if tok.refresh_token:
        account.refresh_token_enc = encrypt(tok.refresh_token)
    if tok.refresh_expires_at:
        account.refresh_expires_at = tok.refresh_expires_at
    if tok.granted_scopes:
        account.granted_scopes = tok.granted_scopes
    if tok.seller_name:
        account.seller_name = tok.seller_name
    if tok.seller_base_region:
        account.base_region = tok.seller_base_region
    account.status = "active"
    account.last_error = None


async def refresh_account(session: AsyncSession, account: SellerAccount) -> str:
    """Refresh the access token. Marks the account reauth_required on failure."""
    lock = _locks.setdefault(account.id, asyncio.Lock())
    async with lock:
        try:
            tok = await tt_auth.refresh_token(
                context.get_http(),
                settings.tiktok_auth_base,
                settings.tiktok_app_key,
                settings.tiktok_app_secret,
                decrypt(account.refresh_token_enc),
            )
        except TikTokAPIError as exc:
            account.status = "reauth_required"
            account.last_error = f"token refresh failed: {exc}"
            await session.commit()
            log.error("account %s token refresh failed: %s", account.id, exc)
            raise
        apply_token(account, tok)
        await session.commit()
        log.info("account %s token refreshed, expires %s", account.id, tok.access_expires_at)
        return tok.access_token


async def valid_access_token(session: AsyncSession, account: SellerAccount) -> str:
    expires = as_utc(account.access_expires_at)
    if expires is None or expires - utcnow() < ON_USE_REFRESH_WINDOW:
        return await refresh_account(session, account)
    return decrypt(account.access_token_enc)


async def call_with_token(
    session: AsyncSession, account: SellerAccount, fn: Callable[[str], Awaitable[T]]
) -> T:
    """Run fn(access_token); on a token error refresh once and retry."""
    token = await valid_access_token(session, account)
    try:
        return await fn(token)
    except TikTokAPIError as exc:
        if not exc.is_token_error:
            raise
        log.warning("account %s token rejected (%s); refreshing and retrying", account.id, exc.code)
        token = await refresh_account(session, account)
        return await fn(token)
