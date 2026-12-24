"""TikTok OAuth routes, shared by the dashboard API and optional standalone server.

Routes:
    GET /login       redirects the seller to the TikTok authorization page
    GET <callback>   receives ?code=..., exchanges it immediately, stores encrypted tokens in the DB,
                     discovers shops, then backfills orders + analytics in the background.
"""

import html
import logging

from fastapi import APIRouter, BackgroundTasks, FastAPI
from fastapi.responses import HTMLResponse, RedirectResponse

from app import db
from app.models import Shop
from app.services import auth_flow, sync

log = logging.getLogger("auth_server")


def _page(title: str, body: str, status: int = 200, result: str | None = None) -> HTMLResponse:
    notify_opener = ""
    if result:
        # This fixed status signal carries no OAuth data; the dashboard validates its origin and popup source.
        notify_opener = (
            "<script>if (window.opener) {"
            f"window.opener.postMessage({{type:'{result}'}}, '*');"
            "window.close();}</script>"
        )
    return HTMLResponse(
        f"<!doctype html><meta charset=utf-8><title>{html.escape(title)}</title>"
        f"<body style='font-family:system-ui;max-width:640px;margin:48px auto;line-height:1.5'>"
        f"<h2>{html.escape(title)}</h2>{body}{notify_opener}</body>",
        status_code=status,
    )


async def _backfill(shop_ids: list[int]) -> None:
    for shop_pk in shop_ids:
        for job, fn in (("backfill", sync.backfill_shop), ("analytics_sync", sync.sync_analytics_shop)):
            try:
                async with sync.track_run(job, shop_pk) as state, db.SessionLocal() as s:
                    state["items"] = await fn(s, await s.get(Shop, shop_pk))
            except Exception:  # noqa: BLE001 - recorded in sync_runs
                log.exception("%s failed for shop %s", job, shop_pk)


def build_router(*, include_home: bool = True) -> APIRouter:
    _, callback_path = auth_flow.callback_bind()
    login_path = auth_flow.login_path()
    router = APIRouter()
    issued_states: set[str] = set()

    if include_home:
        @router.get("/")
        async def home():
            return _page("TikTok Shop connector", f"<p>OK. <a href='{login_path}'>Connect a seller account →</a></p>")

    @router.get(login_path)
    async def login():
        url, state = auth_flow.build_authorize_url()
        issued_states.add(state)
        return RedirectResponse(url)

    @router.get(callback_path)
    async def callback(background: BackgroundTasks, code: str | None = None, state: str | None = None):
        if not code:
            return _page("No code received", "<p>TikTok did not send an authorization code.</p>", 400, "tiktok-auth-failed")
        if state and issued_states and state not in issued_states:
            log.warning("callback with unknown state %r (authorized outside /login?)", state)
        try:
            async with db.SessionLocal() as session:
                account, shops = await auth_flow.connect_with_code(session, code)
        except Exception as exc:  # noqa: BLE001
            log.exception("code exchange failed")
            return _page(
                "Authorization failed",
                f"<p>{html.escape(str(exc))}</p><p>Codes expire quickly - <a href='/login'>try again</a>.</p>",
                400,
                "tiktok-auth-failed",
            )
        log.info("connected seller %s with %d shop(s)", account.seller_name, len(shops))
        background.add_task(_backfill, [s.id for s in shops])
        items = "".join(
            f"<li>{html.escape(s.name or s.shop_id)} [{html.escape(s.region or '')}] {s.currency}</li>" for s in shops
        )
        return _page(
            "Authorization complete",
            f"<p>Seller <b>{html.escape(account.seller_name or account.open_id)}</b> connected.</p>"
            f"<ul>{items}</ul><p>Order history is being backfilled now. You can close this tab.</p>",
            result="tiktok-auth-complete",
        )

    return router


def build_app() -> FastAPI:
    """Optional standalone callback app; production normally uses app.main instead."""
    app = FastAPI(title="TikTok Shop auth callback", docs_url=None, redoc_url=None, openapi_url=None)
    app.include_router(build_router())
    return app
