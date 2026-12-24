import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.auth_server import build_router as build_auth_router
from app.config import settings
from app.routers import auth, metrics, settings as settings_router, shops, webhooks
from app.scheduler import build_scheduler
from app.services import app_settings, context

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
# The order sync runs every few seconds: keep per-request / per-tick chatter out of the log.
for noisy in ("httpx", "apscheduler.executors.default", "apscheduler.scheduler"):
    logging.getLogger(noisy).setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(app: FastAPI):
    scheduler = None
    if settings.enable_scheduler:
        scheduler = build_scheduler(await app_settings.load_order_sync_interval())
        scheduler.start()
    yield
    if scheduler:
        scheduler.shutdown(wait=False)
    await context.close()


app = FastAPI(title="TikTok Shop Seller Dashboard", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth.router)
app.include_router(shops.router)
app.include_router(metrics.router)
app.include_router(webhooks.router)
app.include_router(settings_router.router)
app.include_router(build_auth_router(include_home=False))


@app.get("/api/health")
async def health():
    return {"ok": True, "auth_required": bool(settings.admin_token)}


frontend_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if frontend_dist.is_dir():
    app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="frontend")
