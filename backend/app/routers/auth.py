from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import as_utc, get_session
from app.deps import extract_bearer, get_current_user
from app.models import User
from app.services import auth as auth_service

router = APIRouter(prefix="/api/auth", tags=["auth"])


class RegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=6, max_length=256)
    name: str | None = Field(default=None, max_length=255)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=256)


def _validate_email(email: str) -> str:
    cleaned = auth_service.normalize_email(email)
    if "@" not in cleaned or "." not in cleaned.split("@", 1)[-1]:
        raise HTTPException(status_code=422, detail="enter a valid email address")
    return cleaned


@router.get("/status")
async def auth_status(session: AsyncSession = Depends(get_session)):
    has_users = await auth_service.has_any_user(session)
    return {
        "has_users": has_users,
        "registration_open": not has_users,
        "admin_token_configured": bool(settings.admin_token),
    }


@router.post("/register", status_code=201)
async def register(body: RegisterRequest, session: AsyncSession = Depends(get_session)):
    if await auth_service.has_any_user(session):
        raise HTTPException(
            status_code=403,
            detail="registration is closed because an account already exists; please sign in",
        )
    email = _validate_email(body.email)
    user = await auth_service.create_user(session, email=email, password=body.password, name=body.name)
    token, user_session = await auth_service.create_session(session, user)
    return {
        "token": token,
        "expires_at": as_utc(user_session.expires_at).isoformat(),
        "user": auth_service.user_dict(user),
    }


@router.post("/login")
async def login(body: LoginRequest, session: AsyncSession = Depends(get_session)):
    email = _validate_email(body.email)
    user = await auth_service.authenticate_user(session, email=email, password=body.password)
    if user is None:
        raise HTTPException(status_code=401, detail="invalid email or password")
    token, user_session = await auth_service.create_session(session, user)
    return {
        "token": token,
        "expires_at": as_utc(user_session.expires_at).isoformat(),
        "user": auth_service.user_dict(user),
    }


@router.get("/me")
async def me(user: User = Depends(get_current_user)):
    return {"user": auth_service.user_dict(user)}


@router.post("/logout")
async def logout(
    authorization: str | None = Header(default=None),
    session: AsyncSession = Depends(get_session),
):
    token = extract_bearer(authorization)
    await auth_service.revoke_token(session, token)
    return {"ok": True}
