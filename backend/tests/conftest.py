import os

from cryptography.fernet import Fernet

# Must be set before app modules import settings.
os.environ.update(
    {
        "DATABASE_URL": "sqlite+aiosqlite:///:memory:",
        "FERNET_KEY": Fernet.generate_key().decode(),
        "TIKTOK_APP_KEY": "test_key",
        "TIKTOK_APP_SECRET": "test_secret",
        "TIKTOK_SERVICE_ID": "1234",
        # isolate from the developer's real .env
        "TIKTOK_AUTH_URL": "",
        "TIKTOK_REDIRECT_URI": "",
        "TIKTOK_ANALYTICS_VERSION": "202509",
        "ADMIN_TOKEN": "",
        "ENABLE_SCHEDULER": "false",
    }
)

from datetime import timedelta  # noqa: E402

import httpx  # noqa: E402
import pytest  # noqa: E402
import respx  # noqa: E402

from app import db  # noqa: E402
from app.config import settings  # noqa: E402
from app.models import SellerAccount, Shop  # noqa: E402
from app.services import context, tokens  # noqa: E402
from app.tiktok.client import TikTokClient  # noqa: E402

API = settings.tiktok_api_base
AUTH = settings.tiktok_auth_base


@pytest.fixture
async def session():
    db.configure_engine("sqlite+aiosqlite:///:memory:")
    async with db.engine.begin() as conn:
        await conn.run_sync(db.Base.metadata.create_all)
    async with db.SessionLocal() as s:
        yield s
    await db.engine.dispose()


@pytest.fixture
async def tt():
    """respx router + TikTok client wired into app.services.context (no real network)."""
    with respx.mock(assert_all_called=False) as router:
        http = httpx.AsyncClient()
        client = TikTokClient(settings.tiktok_app_key, settings.tiktok_app_secret, API, http=http, backoff_base=0)
        context.set_clients(client, http)
        yield router
        await http.aclose()
        context.set_clients(None, None)


@pytest.fixture
async def shop(session) -> Shop:
    account = SellerAccount(
        open_id="open_1",
        seller_name="Test Seller",
        base_region="ID",
        access_token_enc=tokens.encrypt("access_1"),
        access_expires_at=db.utcnow() + timedelta(days=7),
        refresh_token_enc=tokens.encrypt("refresh_1"),
        status="active",
    )
    session.add(account)
    await session.flush()
    s = Shop(
        account_id=account.id,
        shop_id="7000",
        cipher="ROW_cipher",
        name="Test Shop ID",
        region="ID",
        currency="IDR",
        timezone="Asia/Jakarta",
        is_active=True,
    )
    session.add(s)
    await session.commit()
    await session.refresh(s)
    return s


def tt_ok(data: dict) -> dict:
    return {"code": 0, "message": "Success", "data": data, "request_id": "req-1"}
