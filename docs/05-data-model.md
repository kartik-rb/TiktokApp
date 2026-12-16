# 05 — Data model

Defined in `backend/app/models.py`. Production uses PostgreSQL, and SQLite works for local dev. JSON columns become `JSONB` on Postgres.

```
seller_accounts 1 ── * shops 1 ── * orders 1 ── * order_line_items
                           │
                           ├── * shop_daily_metrics
                           ├── * webhook_events
                           └── * sync_runs
```

### seller_accounts
One row per authorized seller login, keyed by `open_id`.

| column | notes |
|---|---|
| id | PK |
| open_id | unique |
| seller_name, base_region | from the token response |
| access_token_enc, refresh_token_enc | **Fernet-encrypted** |
| access_expires_at, refresh_expires_at | UTC |
| granted_scopes | JSON list |
| status | `active` \| `reauth_required` \| `disabled` |
| created_at, updated_at | |

### shops
| column | notes |
|---|---|
| id | PK |
| account_id | FK → seller_accounts |
| shop_id | TikTok shop id, unique |
| cipher | required for shop-scoped calls |
| name, code, region | |
| currency, timezone | derived from `region` (see the table below), overridable |
| is_active | jobs only process active shops |
| last_order_sync_at | high-water mark for incremental sync |
| last_analytics_sync_at | |

### orders
Primary key `order_id`. Indexed on `(shop_pk, paid_time)`, `(shop_pk, create_time)` and `(shop_pk, update_time)`.

| column | notes |
|---|---|
| shop_pk | FK → shops.id |
| status | TikTok order status |
| create_time, paid_time, update_time | UTC datetimes |
| currency | |
| total_amount, sub_total, shipping_fee, seller_discount, platform_discount, original_total_product_price | `Numeric(18,2)` |
| buyer_region | |
| units | count of line items, or the sum of their quantities |
| raw | full TikTok order JSON |
| synced_at | |

### order_line_items
PK is `(order_id, line_item_id)`. Columns: `product_id`, `sku_id`, `product_name`, `sku_name`, `quantity`, `sale_price`, and `currency`.

### shop_daily_metrics
PK is `(shop_pk, date, source)`. Columns: `gmv`, `orders`, `units`, `buyers`, `currency`, `raw`, `synced_at`. The `source` is `analytics_api`.

### webhook_events
Columns: `id`, `notification_id` (unique), `type`, `shop_id`, `payload`, `received_at`, `processed_at`, and `error`.

### sync_runs
Columns: `id`, `job`, `shop_pk`, `started_at`, `finished_at`, `status` (`running|ok|error`), `items`, and `error`.

## Region defaults

| Region | Currency | Timezone |
|---|---|---|
| ID | IDR | Asia/Jakarta |
| MY | MYR | Asia/Kuala_Lumpur |
| SG | SGD | Asia/Singapore |
| PH | PHP | Asia/Manila |
| TH | THB | Asia/Bangkok |
| VN | VND | Asia/Ho_Chi_Minh |
| US | USD | America/Los_Angeles |
| GB | GBP | Europe/London |

## Adding more accounts or countries
There are no schema changes. Connect another seller with the script; each of its shops becomes a row, and the jobs pick it up automatically. Cross-country totals (v2) add an `fx_rates(date, currency, rate_to_reporting)` table.
