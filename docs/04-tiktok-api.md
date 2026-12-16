# 04 — TikTok Shop API integration

> TikTok versions its endpoints by date (`/order/202309/...`). If an endpoint below starts failing, check the **Partner Center → API Reference / API Testing Tool** for its current version and update `backend/app/tiktok/endpoints.py`. The analytics version is configurable with `TIKTOK_ANALYTICS_VERSION`.

## Hosts

| Purpose | Base URL |
|---|---|
| Token get / refresh | `https://auth.tiktok-shops.com` |
| Open API | `https://open-api.tiktokglobalshop.com` |
| Seller authorization page (global/SEA) | `https://services.tiktokshop.com/open/authorize?service_id=…` |
| Seller authorization page (US) | `https://services.us.tiktokshop.com/open/authorize?service_id=…` |

## Request signing (`backend/app/tiktok/signer.py`)
Every Open API call carries the following:
- Query parameters `app_key`, `timestamp` (UNIX seconds), `sign`, and `shop_cipher` on shop-scoped APIs.
- Header `x-tts-access-token: <access_token>`.
- Header `content-type: application/json`.

The `sign` value is computed as follows:
1. Take all query parameters **except** `sign` and `access_token`, and sort them by key.
2. Concatenate them as `key1value1key2value2…`.
3. Prepend the request **path**, for example `/order/202309/orders/search`.
4. If the request has a body and isn't `multipart/form-data`, append the exact JSON body string that is sent.
5. Wrap the result in the secret: `app_secret + string + app_secret`.
6. Compute `sign = hex(HMAC_SHA256(key=app_secret, msg=wrapped))`.

The JSON body must be serialized **once**, and those exact bytes are both signed and sent. `client.py` does this.

## Tokens (`backend/app/tiktok/auth.py`)

**Get the token from the auth code**
```
GET https://auth.tiktok-shops.com/api/v2/token/get
    ?app_key=&app_secret=&auth_code=&grant_type=authorized_code
```
**Refresh**
```
GET https://auth.tiktok-shops.com/api/v2/token/refresh
    ?app_key=&app_secret=&refresh_token=&grant_type=refresh_token
```
The response `data` contains the following fields:
- `access_token`
- `access_token_expire_in` (absolute UNIX timestamp)
- `refresh_token`
- `refresh_token_expire_in`
- `open_id`
- `seller_name`
- `seller_base_region`
- `granted_scopes`

## Endpoints used (`backend/app/tiktok/endpoints.py`)

| Name | Method & path | Key inputs | Key outputs |
|---|---|---|---|
| Get Authorized Shops | `GET /authorization/202309/shops` | none (no cipher) | `shops[]: id, name, region, cipher, code, seller_type` |
| Search Orders | `POST /order/202309/orders/search` | query: `page_size` (≤100), `page_token`, `sort_field`, `sort_order`, `shop_cipher`; body: `create_time_ge/lt`, `update_time_ge/lt`, `order_status` | `orders[]`, `next_page_token`, `total_count` |
| Get Order Detail | `GET /order/202309/orders` | `ids` (comma separated, ≤50), `shop_cipher` | `orders[]` |
| Get Shop Performance | `GET /analytics/{ver}/shop/performance` | `start_date_ge`, `end_date_lt` (YYYY-MM-DD), `granularity=1D`, `currency=LOCAL`, `shop_cipher` | `performance.intervals[]: start_date, gmv{amount,currency}, orders, units_sold, buyers…` |

### Order fields we persist
- `id`, `status`, `create_time`, `update_time`, `paid_time` (UNIX seconds)
- `payment`: `currency`, `total_amount`, `sub_total`, `shipping_fee`, `seller_discount`, `platform_discount`, `original_total_product_price`. These are **strings** and are parsed as `Decimal`.
- `line_items[]`: `id`, `product_id`, `sku_id`, `product_name`, `sku_name`, `sale_price`, `quantity`. In 202309 each line item is usually one unit, so a missing `quantity` counts as 1.
- `recipient_address.region_code`
- The full order is also kept in `orders.raw`, so new fields can be used later without a re-sync.

Order statuses: `UNPAID`, `ON_HOLD`, `AWAITING_SHIPMENT`, `PARTIALLY_SHIPPING`, `AWAITING_COLLECTION`, `IN_TRANSIT`, `DELIVERED`, `COMPLETED`, `CANCELLED`.

## Webhooks (`backend/app/tiktok/webhook.py`)
- **Signature**: the `Authorization` header equals `hex(HMAC_SHA256(key=app_secret, msg=app_key + raw_body))`. It is compared in constant time.
- **Payload**: `{ "type": 1, "tts_notification_id", "shop_id", "timestamp", "data": { "order_id", "order_status", "update_time" } }`. Type `1` is Order Status Change.
- The endpoint answers 200 quickly and processes the event in a background task.

## Response envelope and errors
Responses look like `{ "code": 0, "message": "Success", "data": {...}, "request_id": "..." }`. A `code` other than 0 is an error, raised as `TikTokAPIError(code, message, request_id)`. Always log `request_id`, because TikTok support asks for it.

| Situation | Handling |
|---|---|
| HTTP 429 / 5xx | Retry with backoff (0.5s, 1s, 2s, 4s plus jitter) |
| Token expired or invalid (codes `105001`, `105002`; check the current list in the docs) | Refresh once, then retry |
| Missing scope or package (`1050xx`/permission) | No retry. Shown in sync status. |
| Analytics not approved | Analytics sync is skipped, and computed GMV is used for every day |
