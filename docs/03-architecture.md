# 03 — Architecture

```
            ┌──────────────── TikTok Shop Open Platform ────────────────┐
            │ auth.tiktok-shops.com      open-api.tiktokglobalshop.com   │
            └────▲──────────────▲───────────────────────┬────────────────┘
     token get / │      signed   │ REST                  │ webhooks (Order Status Change)
     refresh     │      requests │                       ▼
┌────────────────┴───────────────┴───────────────────────────────────────────┐
│ backend (FastAPI, Python)                                                   │
│  scripts/connect_shop.py ──► services/auth_flow.py ──► tiktok/auth.py       │
│  tiktok/client.py   signs (tiktok/signer.py), retries, refreshes tokens     │
│  services/sync.py   backfill · incremental orders · analytics · webhook     │
│  scheduler.py       APScheduler jobs (see below)                            │
│  services/metrics.py  GMV / orders / AOV in the shop's local timezone       │
│  routers/*          REST API under /api (bearer ADMIN_TOKEN)                │
└───────────────┬─────────────────────────────────────────────▲───────────────┘
                │ SQLAlchemy (async)                          │ JSON, polled every 30s
         ┌──────▼──────┐                               ┌──────┴────────┐
         │ PostgreSQL  │  (SQLite for zero-setup dev)  │ frontend      │
         └─────────────┘                               │ React + Vite  │
                                                       └───────────────┘
```

## Data flow
1. **Connect**: the `connect_shop` script exchanges the auth code for tokens, which are encrypted with Fernet and stored in `seller_accounts`. It calls *Get Authorized Shops*, upserts `shops` with their cipher, region, currency and timezone, and backfills the last 30 days of orders.
2. **Incremental sync** (every `ORDER_SYNC_INTERVAL_SECONDS`, default 120s): for each active shop it searches orders with `update_time >= last_order_sync_at − 5 min`. The overlap protects against clock skew and late writes. New orders and status changes, such as cancellations, are upserted.
3. **Webhooks** (optional, near-instant): an Order Status Change webhook is verified and stored in `webhook_events`. The backend then fetches the changed order with *Get Order Detail* and upserts it. Duplicate notifications are ignored by `tts_notification_id`.
4. **Analytics sync** (hourly): *Get Shop Performance* is called for the last 30 days and written to `shop_daily_metrics` (source `analytics_api`). These official numbers are used for closed days.
5. **Metrics API**: `/api/metrics/*` aggregates `orders` in the shop's timezone (see [06](06-gmv-definition.md)).
6. **Dashboard**: React polls the metrics endpoints every 30 seconds.

## Scheduler jobs

| Job | Interval | What it does |
|---|---|---|
| `order_sync` | 120s | Incremental order sync for every active shop |
| `analytics_sync` | 1h | Official daily performance, last 30 days |
| `token_refresh` | 6h | Refreshes access tokens that expire within 24h |

All jobs use `max_instances=1` and `coalesce=True`, so a slow run never overlaps itself. Every run is recorded in `sync_runs`.

## Failure handling
- HTTP 429 and 5xx responses are retried with exponential backoff and jitter, up to 4 attempts.
- On an expired-token error the client refreshes once and retries the request.
- A refresh failure marks the account `reauth_required`, and the dashboard shows it.
- Upserts are idempotent, so re-running any sync is safe.

## Scaling to many accounts and countries (v2)
- The jobs already loop over every `active` shop, and nothing is hard-coded to one shop.
- Each shop carries its own `currency` and `timezone`. Cross-country totals need an FX table, a reporting currency, and an aggregate endpoint.
- Past roughly 20 shops, move jobs to a queue (Celery, RQ or Arq) and keep per-shop rate limits.
