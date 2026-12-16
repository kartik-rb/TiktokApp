from app import scheduler
from tests.test_api import client


async def test_change_sync_interval_at_runtime(session):
    sched = scheduler.build_scheduler(10)
    sched.start(paused=True)
    try:
        async with client() as c:
            r = await c.get("/api/settings/sync")
            assert r.status_code == 200 and r.json()["order_sync_interval_seconds"] == 10

            r = await c.put("/api/settings/sync", json={"order_sync_interval_seconds": 30})
            assert r.status_code == 200 and r.json()["order_sync_interval_seconds"] == 30
            assert sched.get_job("order_sync").trigger.interval.total_seconds() == 30

            assert (await c.put("/api/settings/sync", json={"order_sync_interval_seconds": 2})).status_code == 422
            assert (await c.get("/api/settings/sync")).json()["order_sync_interval_seconds"] == 30  # persisted
    finally:
        sched.shutdown(wait=False)


async def test_toggle_enabled_apis(session):
    async with client() as c:
        r = await c.get("/api/settings/sync")
        assert r.status_code == 200
        assert r.json()["apis"] == {"orders": True, "analytics": True, "token_refresh": True}

        r = await c.put("/api/settings/apis", json={"analytics": False})
        assert r.status_code == 200
        assert r.json()["apis"] == {"orders": True, "analytics": False, "token_refresh": True}

        # Persists on subsequent reads
        assert (await c.get("/api/settings/sync")).json()["apis"]["analytics"] is False

        r = await c.put("/api/settings/apis", json={"analytics": True, "token_refresh": False})
        assert r.status_code == 200
        assert r.json()["apis"] == {"orders": True, "analytics": True, "token_refresh": False}
