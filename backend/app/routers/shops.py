import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import as_utc, get_session
from app.deps import require_admin, resolve_shop
from app.models import SellerAccount, Shop, SyncRun
from app.services import accounts as accounts_service
from app.services import app_settings, auth_flow, sync

log = logging.getLogger("shops")

router = APIRouter(prefix="/api", tags=["shops"], dependencies=[Depends(require_admin)])


class ShopUpdate(BaseModel):
    is_active: bool


async def _backfill_new(shop_pks: list[int]) -> None:
    """Backfill orders + analytics for shops that have never been synced."""
    from app import db

    jobs = []
    if await app_settings.is_api_enabled("orders"):
        jobs.append(("backfill", sync.backfill_shop))
    if await app_settings.is_api_enabled("analytics"):
        jobs.append(("analytics_sync", sync.sync_analytics_shop))
    for shop_pk in shop_pks:
        for job, fn in jobs:
            try:
                async with sync.track_run(job, shop_pk) as state, db.SessionLocal() as s:
                    state["items"] = await fn(s, await s.get(Shop, shop_pk))
            except Exception:  # noqa: BLE001 - recorded in sync_runs
                log.exception("%s failed for shop %s", job, shop_pk)


def _iso(dt):
    return as_utc(dt).isoformat() if dt else None


def shop_dict(s: Shop) -> dict:
    return {
        "id": s.id,
        "shop_id": s.shop_id,
        "name": s.name,
        "code": s.code,
        "region": s.region,
        "currency": s.currency,
        "timezone": s.timezone,
        "is_active": s.is_active,
        "account_id": s.account_id,
        "last_order_sync_at": _iso(s.last_order_sync_at),
        "last_analytics_sync_at": _iso(s.last_analytics_sync_at),
    }


@router.get("/accounts")
async def list_accounts(session: AsyncSession = Depends(get_session)):
    accounts = (await session.execute(select(SellerAccount).order_by(SellerAccount.id))).scalars().all()
    return [
        {
            "id": a.id,
            "open_id": a.open_id,
            "seller_name": a.seller_name,
            "base_region": a.base_region,
            "status": a.status,
            "last_error": a.last_error,
            "access_expires_at": _iso(a.access_expires_at),
            "refresh_expires_at": _iso(a.refresh_expires_at),
            "granted_scopes": a.granted_scopes or [],
            "shops": [shop_dict(s) for s in a.shops],
        }
        for a in accounts
    ]


@router.get("/shops")
async def list_shops(session: AsyncSession = Depends(get_session)):
    shops = (await session.execute(select(Shop).order_by(Shop.id))).scalars().all()
    return [shop_dict(s) for s in shops]


@router.get("/auth/connect")
async def connect_link():
    """TikTok seller authorization link for connecting another account.

    TikTok redirects back to TIKTOK_REDIRECT_URI, which is served by `scripts.connect_shop serve`:
    it exchanges the code, stores the account, discovers its shops and starts the backfill.
    """
    try:
        url, _ = auth_flow.build_authorize_url()
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"authorize_url": url, "redirect_uri": settings.tiktok_redirect_uri or None}


class CodeExchange(BaseModel):
    code: str  # the bare auth code, or the whole URL TikTok redirected to (…/callback?code=…)


@router.post("/auth/exchange")
async def exchange_code(body: CodeExchange, background: BackgroundTasks, session: AsyncSession = Depends(get_session)):
    """Finish a connect without the callback server: paste the redirect URL (or code) from the browser.

    Useful when TIKTOK_REDIRECT_URI points at a server that isn't running, or at another machine.
    Codes expire within minutes, so paste it right after authorizing.
    """
    if not body.code.strip():
        raise HTTPException(status_code=400, detail="paste the URL TikTok redirected you to, or the code")
    try:
        account, shops = await auth_flow.connect_with_code(session, body.code)
    except Exception as exc:  # noqa: BLE001 - surface TikTok's message (expired / already used code)
        raise HTTPException(status_code=400, detail=f"code exchange failed: {exc}") from exc
    background.add_task(_backfill_new, [s.id for s in shops])
    return {"account_id": account.id, "seller_name": account.seller_name, "shops": [shop_dict(s) for s in shops]}


@router.patch("/shops/{shop_pk}")
async def update_shop(shop_pk: int, body: ShopUpdate, session: AsyncSession = Depends(get_session)):
    """Enable or disable a shop. Disabled shops are skipped by every sync job and hidden from the dashboard."""
    shop = await session.get(Shop, shop_pk)
    if shop is None:
        raise HTTPException(status_code=404, detail="shop not found")
    shop.is_active = body.is_active
    await session.commit()
    return shop_dict(shop)


@router.post("/accounts/{account_id}/discover")
async def rediscover_shops(
    account_id: int, background: BackgroundTasks, session: AsyncSession = Depends(get_session)
):
    """Re-read the account's authorized shops from TikTok (e.g. after the seller opened a new shop)."""
    account = await session.get(SellerAccount, account_id)
    if account is None:
        raise HTTPException(status_code=404, detail="account not found")
    known = set((await session.execute(select(Shop.id).where(Shop.account_id == account_id))).scalars())
    try:
        shops = await auth_flow.discover_shops(session, account)
    except Exception as exc:  # noqa: BLE001 - surface TikTok errors to the UI
        raise HTTPException(status_code=502, detail=f"could not fetch shops from TikTok: {exc}") from exc
    new = [s.id for s in shops if s.id not in known]
    if new:
        background.add_task(_backfill_new, new)
    return {"shops": [shop_dict(s) for s in shops], "new_shop_ids": new}


@router.delete("/accounts/{account_id}")
async def disconnect_account(account_id: int, session: AsyncSession = Depends(get_session)):
    """Remove the account, its shops and all their synced orders and metrics from this dashboard.

    This does not revoke the app's authorization on TikTok's side; the seller does that in Seller Center.
    """
    account = await session.get(SellerAccount, account_id)
    if account is None:
        raise HTTPException(status_code=404, detail="account not found")
    removed = await accounts_service.delete_account(session, account)
    return {"deleted": True, "shops_removed": removed}


@router.get("/sync/status")
async def sync_status(limit: int = 30, session: AsyncSession = Depends(get_session)):
    runs = (await session.execute(select(SyncRun).order_by(SyncRun.id.desc()).limit(limit))).scalars().all()
    return [
        {
            "id": r.id,
            "job": r.job,
            "shop_id": r.shop_pk,
            "status": r.status,
            "items": r.items,
            "error": r.error,
            "started_at": _iso(r.started_at),
            "finished_at": _iso(r.finished_at),
        }
        for r in runs
    ]


@router.post("/sync/run")
async def run_sync(background: BackgroundTasks, shop: Shop = Depends(resolve_shop)):
    async def _run(shop_pk: int):
        from app import db

        jobs = []
        if await app_settings.is_api_enabled("orders"):
            jobs.append(("order_sync", sync.incremental_sync_shop))
        if await app_settings.is_api_enabled("analytics"):
            jobs.append(("analytics_sync", sync.sync_analytics_shop))
        for job, fn in jobs:
            try:
                async with sync.track_run(job, shop_pk) as state, db.SessionLocal() as s:
                    state["items"] = await fn(s, await s.get(Shop, shop_pk))
            except Exception:  # noqa: BLE001 - recorded in sync_runs
                pass

    background.add_task(_run, shop.id)
    return {"queued": True, "shop_id": shop.id}
