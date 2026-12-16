import json
import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import get_session
from app.models import WebhookEvent
from app.services import sync
from app.tiktok.webhook import verify_signature

log = logging.getLogger("webhooks")
router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])


@router.post("/tiktok")
async def tiktok_webhook(request: Request, background: BackgroundTasks, session: AsyncSession = Depends(get_session)):
    raw = await request.body()
    if not verify_signature(settings.tiktok_app_key, settings.tiktok_app_secret, raw, request.headers.get("authorization")):
        log.warning("rejected webhook with bad signature")
        raise HTTPException(status_code=401, detail="bad signature")
    try:
        payload = json.loads(raw)
    except ValueError:
        raise HTTPException(status_code=400, detail="invalid JSON")

    notification_id = payload.get("tts_notification_id")
    if notification_id:
        existing = (
            await session.execute(select(WebhookEvent.id).where(WebhookEvent.notification_id == str(notification_id)))
        ).scalar_one_or_none()
        if existing:
            return {"ok": True, "duplicate": True}

    event = WebhookEvent(
        notification_id=str(notification_id) if notification_id else None,
        type=payload.get("type"),
        shop_id=str(payload.get("shop_id")) if payload.get("shop_id") else None,
        payload=payload,
    )
    session.add(event)
    await session.commit()
    background.add_task(sync.process_webhook_event, event.id)
    return {"ok": True}
