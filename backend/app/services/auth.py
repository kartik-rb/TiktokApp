"""User registration, password hashing (stdlib scrypt), and SQLite-backed sessions."""

import hashlib
import hmac
import secrets
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import as_utc, utcnow
from app.models import User, UserSession

SESSION_TTL_DAYS = 7
_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32


def normalize_email(email: str) -> str:
    return email.strip().lower()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, n_s, r_s, p_s, salt_hex, hash_hex = stored_hash.split("$", 5)
        if scheme != "scrypt":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n_s),
            r=int(r_s),
            p=int(p_s),
            dklen=len(expected),
        )
        return hmac.compare_digest(derived, expected)
    except (ValueError, TypeError):
        return False


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def user_dict(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "created_at": as_utc(user.created_at).isoformat() if user.created_at else None,
    }


async def has_any_user(session: AsyncSession) -> bool:
    count = (await session.execute(select(func.count(User.id)))).scalar_one()
    return count > 0


async def get_user_by_email(session: AsyncSession, email: str) -> User | None:
    return (await session.execute(select(User).where(User.email == normalize_email(email)))).scalar_one_or_none()


async def create_user(session: AsyncSession, email: str, password: str, name: str | None = None) -> User:
    user = User(
        email=normalize_email(email),
        name=(name or "").strip() or None,
        password_hash=hash_password(password),
        is_active=True,
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


async def authenticate_user(session: AsyncSession, email: str, password: str) -> User | None:
    user = await get_user_by_email(session, email)
    if user is None or not user.is_active:
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user


async def create_session(session: AsyncSession, user: User, ttl_days: int = SESSION_TTL_DAYS) -> tuple[str, UserSession]:
    token = secrets.token_urlsafe(32)
    expires_at = utcnow() + timedelta(days=ttl_days)
    row = UserSession(
        user_id=user.id,
        token_hash=hash_token(token),
        expires_at=expires_at,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return token, row


async def get_user_by_token(session: AsyncSession, token: str) -> User | None:
    if not token:
        return None
    token_h = hash_token(token)
    row = (await session.execute(select(UserSession).where(UserSession.token_hash == token_h))).scalar_one_or_none()
    if row is None:
        return None
    if as_utc(row.expires_at) <= utcnow():
        await session.delete(row)
        await session.commit()
        return None
    user = row.user
    if user is None or not user.is_active:
        return None
    return user


async def revoke_token(session: AsyncSession, token: str) -> None:
    if not token:
        return
    await session.execute(delete(UserSession).where(UserSession.token_hash == hash_token(token)))
    await session.commit()
