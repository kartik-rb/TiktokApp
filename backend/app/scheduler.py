from datetime import datetime, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.config import settings
from app.services import sync

MIN_ORDER_SYNC_SECONDS = 5
MAX_ORDER_SYNC_SECONDS = 3600

_scheduler: AsyncIOScheduler | None = None


def build_scheduler(order_sync_seconds: int | None = None) -> AsyncIOScheduler:
    global _scheduler
    sched = AsyncIOScheduler(job_defaults={"max_instances": 1, "coalesce": True, "misfire_grace_time": 60})
    now = datetime.now()
    sched.add_job(
        sync.run_order_sync_all, "interval", seconds=order_sync_seconds or settings.order_sync_interval_seconds,
        id="order_sync", next_run_time=now + timedelta(seconds=5),
    )
    sched.add_job(
        sync.run_analytics_sync_all, "interval", seconds=settings.analytics_sync_interval_seconds,
        id="analytics_sync", next_run_time=now + timedelta(seconds=30),
    )
    sched.add_job(
        sync.run_token_refresh_all, "interval", seconds=settings.token_refresh_interval_seconds,
        id="token_refresh", next_run_time=now + timedelta(seconds=15),
    )
    sched.add_job(sync.prune_sync_runs, "interval", hours=24, id="prune_sync_runs", next_run_time=now + timedelta(minutes=1))
    _scheduler = sched
    return sched


def set_order_sync_interval(seconds: int) -> bool:
    """Apply a new order-sync interval to the running scheduler. The next run happens right away."""
    if _scheduler is None or _scheduler.get_job("order_sync") is None:
        return False
    _scheduler.reschedule_job("order_sync", trigger="interval", seconds=seconds)
    _scheduler.modify_job("order_sync", next_run_time=datetime.now(_scheduler.timezone))
    return True


def next_order_sync() -> datetime | None:
    job = _scheduler.get_job("order_sync") if _scheduler else None
    return job.next_run_time if job else None
