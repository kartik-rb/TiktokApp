# 06 — GMV definition & reconciliation

## Computed GMV (live, from orders)
Implemented in `backend/app/services/metrics.py`.

```
GMV(window) = Σ  order.<GMV_AMOUNT_FIELD>
              over orders of the shop
              where status != 'UNPAID'
                and (GMV_INCLUDE_CANCELLED or status != 'CANCELLED')
                and <GMV_TIME_BASIS>_time ∈ window   (window in shop-local time)
```

| Setting (`.env`) | Default | Options |
|---|---|---|
| `GMV_AMOUNT_FIELD` | `total_amount` | `total_amount` (what the buyer paid, including shipping and tax), `sub_total`, `original_total_product_price` (list price before any discount) |
| `GMV_TIME_BASIS` | `paid` | `paid` (paid_time, falling back to create_time), `create` |
| `GMV_INCLUDE_CANCELLED` | `true` | `true` gives gross GMV, the way TikTok reports it; `false` gives net |

The other metrics use the same order set:
- **Orders** is the count.
- **Units** is the sum of line item quantities.
- **AOV** is GMV ÷ Orders.
- **Buyers** is the number of distinct `user_id`.

**Day boundaries** use the shop's local timezone, for example 00:00 to 24:00 Asia/Jakarta for an ID shop. "Yesterday at the same time" compares today 00:00 to now with yesterday 00:00 to (now − 24h).

## Official GMV (closed days, analytics API)
The hourly analytics sync stores TikTok's own daily GMV in `shop_daily_metrics`. For the 30-day trend, the API returns:
- The **analytics_api** value for a closed day when it exists.
- The **computed** value for today, and for any day analytics doesn't cover.

Historical analytics values are frozen after `ANALYTICS_FREEZE_AFTER_DAYS` (15 days by default). Once an
older closed day is stored, later analytics syncs retain that snapshot while recent days continue to refresh.

Each point carries a `source` field, so the UI can mark it.

## Reconciling with Seller Center
1. Pick a closed day.
2. Compare Seller Center → Data Compass → GMV with `/api/metrics/daily` for that day (the analytics source) and with the computed value.
3. If the computed value differs consistently, adjust `GMV_AMOUNT_FIELD`, `GMV_TIME_BASIS` or `GMV_INCLUDE_CANCELLED`. TikTok's GMV definition can differ by market and by how platform discounts are treated.
4. Record the chosen settings and the observed variance below.

| Date checked | Seller Center GMV | analytics_api | computed | settings | note |
|---|---|---|---|---|---|
| _tbd_ | | | | | |
