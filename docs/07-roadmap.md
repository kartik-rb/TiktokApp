# 07 — Roadmap

## v1: one account, one SEA country (current)
- [x] Documentation
- [x] Signed TikTok client, token get and refresh, script-based connect
- [x] Order backfill, incremental sync, and webhook ingestion
- [x] Official daily performance (analytics) sync
- [x] Live metrics API and React dashboard
- [ ] Reconcile GMV against Seller Center and lock the settings ([06](06-gmv-definition.md))
- [ ] Deploy (single VM or container host, Postgres, HTTPS for webhooks)

## v2: many accounts and countries
- [x] "Connect account" button: `GET /api/auth/connect` returns the authorize link, and the callback server finishes the connect
- [x] Account and shop management UI: enable or disable shops (`PATCH /api/shops/{id}`), refresh shops (`POST /api/accounts/{id}/discover`), disconnect (`DELETE /api/accounts/{id}`)
- [x] Shop picker grouped by seller account
- An `fx_rates` table with a daily FX job and a reporting currency setting
- A portfolio view: total GMV across shops and countries, with per-country breakdown
- Per-shop rate limiting, and a job queue once there are more than about 20 shops

## v3: deeper analytics
See [08-marketing-product-promotion-apis.md](08-marketing-product-promotion-apis.md) for the API research and a suggested order.
- Product catalog and official product/SKU performance
- Promotions panel (activities and coupons, read-only)
- LIVE-stream GMV (LIVE analytics APIs) and video GMV
- Product and SKU performance, and creator/affiliate performance
- Alerts: GMV pacing below target, token about to expire, sync failures (Slack/email)
- User accounts with roles (viewer, admin) in place of the single admin token
