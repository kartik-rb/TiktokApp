# 08 — Product, promotion and marketing APIs (research, Dec 2026)

This lists the TikTok APIs that could extend the dashboard beyond orders and shop-level GMV, and a suggested order for integrating them.

> **Verify before building.** TikTok versions each API group separately (`202309`, `202405`, `202502`, `202509`, `202510`…). The paths below come from the Partner Center docs and SDK guides found in December 2026. Open each page in **Partner Center → API Reference** (or the API Testing Tool) to confirm the current version, request schema and scope. Then add it to `backend/app/tiktok/endpoints.py`, as with the order APIs ([04](04-tiktok-api.md)). Rows marked ⚠️ were seen only in third-party sources or without a confirmed path.

## Mapping the TiktokScraper reports to official APIs

`D:\AGL\TiktokScraper` downloads these Seller Center pages with a browser (`config/reports/*.yaml`). This table shows which API returns the same data, checked against the columns of real exports in `downloads/id_dettol/`.

| Scraper report | Seller Center page | Export columns | Official API | Coverage |
|---|---|---|---|---|
| `product_analysis` | Data Compass › Product analysis (`/compass/product-analysis`) | Product, GMV, GMV split into Seller LIVE / Seller video / Creator LIVE / Creator video / Product card, orders, SKU orders, items sold, customers, AOV, impressions, clicks, CTR, add-to-cart, CTOR, refunds, tax, shop-tab metrics | **Partner API, Analytics:** `GET /analytics/202405/shop_products/performance` (list, one row per product; check whether a 202509 version exists) and `GET /analytics/202509/shop_products/{product_id}/performance` (detail, split by content type) | **Most of it.** Core GMV, orders, units, impressions, clicks and CTR are covered. Check in the API reference whether the LIVE/video/creator GMV split, add-to-cart, tax, refunds and shop-tab fields are in the response. Uses the same app, token and scope (`data.shop_analytics.public.read`) we already have. |
| `promotion_analytics` | Data Compass › Marketing analytics › Promotions (`/compass/promotion-analytics`) | ID, Promotion name, Status, Period, Type, **GMV, Orders, Avg. daily customers, AOV, Discount amount, ROI, Items sold, Avg. discount rate** | **Partner API, Promotion:** `POST /promotion/202309/activities/search` + `GET /promotion/202309/activities/{id}` | **Partly.** The API returns the first five columns: ID, name, status, period and type. **No official endpoint returns promotion GMV, orders or ROI.** |
| `promotion_products` | Same page › "Related products" tab | Product, Promotion GMV, AOV, Product discount, Impressions, Clicks, CTR, CTOR, Orders, Items sold, % of GMV from promotions, ROI | Promotion API (activity → products and SKUs) | **Partly.** We get which products are in which promotion. Promotion-only impressions and clicks are **not** available. |
| `ads_creation_dashboard` / `shop_ads` | Marketing › Shop ads › Creatives / Bulk export | Campaign ID and name, SPU ID, product, creative type, **Cost, SKU orders, Cost per order, Gross revenue, ROI, Product ad impressions, Product ad clicks, click rate, conversion rate, video view rates**, status, currency | **TikTok API for Business, GMV Max:** `GET /open_api/v1.3/gmv_max/report/get/` with creative-level dimension `item_id` (plus `campaign_id`) and metrics `cost`, `orders`, `cost_per_order`, `gross_revenue`, `roi`, `product_impressions`, `product_clicks`… | **Yes, close to 1:1.** "Shop ads" in Seller Center *is* GMV Max. But this needs a **separate TikTok for Business developer app** and advertiser authorization: a different OAuth flow, token, and host. |

### Computing promotion GMV ourselves (the gap above)

The orders we already sync have, per line item, `product_id`, `sku_id`, `sale_price`, `original_price`, `seller_discount` and `platform_discount`. **They don't have a promotion or activity ID** (checked in the local DB's `orders.raw`). An approximation is possible:

1. Sync activities with the Promotion API: ID, name, type, `begin_time`/`end_time`, and the products/SKUs in each.
2. Attribute a line item to an activity when its SKU is in the activity, the order's `paid_time` falls in the activity window, and `seller_discount > 0`.
3. Then GMV, orders, items sold, discount amount and AOV per promotion follow. ROI = GMV ÷ discount amount, which is how Seller Center appears to define it; check against an export.

The weak spot is overlapping promotions on the same SKU, such as a flash deal during a running discount. Those can't be told apart, so the figures won't match Seller Center exactly. **Recommendation:** keep the scraper's `promotion_analytics` and `promotion_products` until the computed numbers are reconciled against a few exports.

### The other scraper reports, for completeness

| Scraper report | Official API |
|---|---|
| `live_linked`, `live_affiliate` | `GET /analytics/202509/shop_lives/performance` (list) + `/analytics/202510/shop_lives/{live_id}/performance_per_minutes`. Line items also carry `room_id`, which links each sale to its LIVE. Affiliate LIVEs: Affiliate Seller API. |
| `video_linked`, `video_affiliate` | `GET /analytics/202605/shop_videos/performance` (list) + `/analytics/202509/shop_videos/{video_id}/performance` |
| `transaction_analysis`, `data_overview` | `GET /analytics/{ver}/shop/performance` (already used for daily GMV) + `performance_per_hour` (202510) |
| `affiliate_transaction_analysis` | Affiliate Seller API orders (needs the affiliate scope) |

---

There are two separate API families:

| Family | Host | Auth | Covers |
|---|---|---|---|
| **TikTok Shop Partner API** (what we use today) | `open-api.tiktokglobalshop.com` | Our app key and secret plus the seller's access token, signed requests | Products, promotions, coupons, affiliate, shop/product/video/LIVE analytics |
| **TikTok API for Business** (Marketing API) | `business-api.tiktok.com/open_api/v1.3` | A separate Business developer app, with an advertiser access token from a different OAuth flow | Ads spend and ROAS, GMV Max campaigns |

The Partner API reuses everything we already have: the signer, token refresh, and the shop cipher. The Marketing API needs its own app registration, OAuth flow and token table.

---

## 1. Product APIs (Partner API)

| What | Method & path | Notes |
|---|---|---|
| Search products | `POST /product/202502/products/search` | Paged product list with status, SKUs and stock. Use it to build a `products` table (title, image, price, stock, status). |
| Get product | `GET /product/202309/products/{product_id}` ⚠️ version | Full detail for one product, including images and SKUs. |
| Global / shop categories | `GET /product/202309/global_categories` | Groups products by category. |
| **Product performance list** | `GET /analytics/202509/shop_products/performance` ⚠️ path | GMV, units, impressions, page views and CTR per product over a date range. Our "Top products" panel currently computes this from orders. |
| Product performance detail | `GET /analytics/202509/shop_products/{product_id}/performance` | Takes `start_date_ge`, `end_date_lt`, `granularity`, `currency`. One product over time, split by traffic source. |
| SKU performance list | `GET /analytics/202509/shop_skus/performance` | `start_date_ge` is required. Optional `product_ids` filter. Currency can be `LOCAL` or `USD`. |

Scope: product APIs need the **Product** scope, and analytics needs `data.shop_analytics.public.read`, which we already use for shop performance.

## 2. Promotion and coupon APIs (Partner API)

| What | Method & path | Notes |
|---|---|---|
| Search activities | `POST /promotion/202309/activities/search` | Lists seller promotions (discounts, flash deals, bundles) with status and time window. |
| Get activity | `GET /promotion/202309/activities/{activity_id}` | Scope `seller.promotion.info`. Returns the activity with its products and SKUs. |
| Create / update / deactivate activity | `POST /promotion/202309/activities`, `PUT …/{id}`, `POST …/{id}/deactivate` ⚠️ exact paths | Write access. Types include `DIRECT_DISCOUNT`, `FIXED_PRICE`, `BUY_MORE_SAVE_MORE`, `FLASHSALE`. Older guides say flash deals could not be created via API. Check whether that is still true. |
| Add/update/remove activity products | `PUT` / `DELETE /promotion/202309/activities/{id}/products` ⚠️ | Discount value per product or SKU. |
| Search coupons | `POST /promotion/202406/coupons/search` ⚠️ version and path | Read-only. Older guides say coupons can't be **created** through the API. |
| Get coupon | `GET /promotion/202406/coupons/{coupon_id}` ⚠️ | |

**What this lets the dashboard show:** a "Promotions" panel listing live and upcoming campaigns, and GMV during each campaign window compared with the window before it. The order lines already carry `seller_discount` and `platform_discount`, so discount cost comes free.

## 3. Affiliate / creator marketing (Partner API, "Affiliate Seller")

| What | Method & path | Notes |
|---|---|---|
| Open collaboration settings | `/affiliate_seller/202405/open_collaboration_settings` | Default commission for all creators |
| Create / search open collaborations | `/affiliate_seller/202405/open_collaborations…` | Products open to every creator on Creator Marketplace |
| Target collaborations | `/affiliate_seller/202405/target_collaborations…` | Invite-only plans for chosen creators |
| Product promotion link | `POST /affiliate_seller/202405/products/{product_id}/promotion_link/generate` | Shareable affiliate link |
| Affiliate orders | `/affiliate_seller/…/orders/search` ⚠️ | Orders attributed to creators, with commission. Needed for creator GMV. |

Some sources say the current generation is `202412`, so confirm the version. These APIs need the **Affiliate Seller** scope, which may need separate approval in Partner Center.

## 4. Content analytics: videos and LIVE (Partner API)

| What | Method & path | Notes |
|---|---|---|
| Video performance detail | `GET /analytics/202509/shop_videos/{video_id}/performance` | GMV, views and clicks per shoppable video |
| Video performance list | `GET /analytics/202509/shop_videos/performance` ⚠️ | |
| Shop performance per hour | `GET /analytics/202510/shop/performance/{date}/performance_per_hour` ⚠️ path | Official hourly GMV. It could replace or verify our order-computed hourly chart. |
| LIVE minute performance | `GET /analytics/202510/shop_lives/{live_id}/performance_per_minutes` | Available only after the LIVE ends, and only for the shop's official or marketing accounts |

Scope: `data.shop_analytics.public.read`.

## 5. Paid ads: GMV Max (TikTok API for Business)

| What | Method & path |
|---|---|
| Stores eligible for GMV Max | `GET /open_api/v1.3/gmv_max/store/list/` (check `is_gmv_max_available`) |
| List campaigns | `GET /open_api/v1.3/gmv_max/campaign/get/` |
| Campaign detail | `GET /open_api/v1.3/campaign/gmv_max/info/` |
| **Report** | `GET /open_api/v1.3/gmv_max/report/get/`: `advertiser_id`, `store_ids`, `start_date`, `end_date`, `metrics`, `dimensions`. Filter by `gmv_max_promotion_types` (`PRODUCT` / `LIVE`). |
| Generic ad reports | `GET /open_api/v1.3/report/integrated/get/` (sync), `/report/task/create/` (async) |

This adds **ad spend, ROAS and ad-attributed GMV** next to organic GMV. It needs a separate Business API app and advertiser authorization. Store the advertiser accounts in their own table and link them to `shops` through `store_id`.

---

## Suggested integration order

| # | Feature | Replaces scraper report | APIs | Effort | Why |
|---|---|---|---|---|---|
| 1 | **Product analysis** | `product_analysis` | `shop_products/performance` (list + detail), `shop_skus/performance`, products search for names/images | M | Same app and token, read-only, and the closest 1:1 replacement |
| 2 | **Promotions list + computed promotion GMV** | `promotion_analytics`, `promotion_products` (partly) | activities search/get, joined with our order line items | M | The list is exact. GMV/ROI is an estimate, so keep the scraper running alongside until it reconciles. |
| 3 | **Shop ads / GMV Max** | `ads_creation_dashboard`, `shop_ads` | Business API `gmv_max/report/get` | L | Full replacement, but needs a TikTok for Business app, advertiser OAuth and a new token table |
| 4 | Official hourly GMV | `data_overview` (partly) | `performance_per_hour` | S | Checks the order-computed hourly chart |
| 5 | Video / LIVE GMV | `video_*`, `live_*` | `shop_videos`, `shop_lives` | M | |
| 6 | Affiliate / creator GMV | `*_affiliate`, `affiliate_transaction_analysis` | Affiliate Seller API | L | Needs extra scope approval |
| 7 | Promotion **write** (create discounts from the dashboard) | none | activity create/update | L | Changes live prices. Needs user roles and an audit log first. |

Before starting #1 or #2, check **Partner Center → your app → Scopes / API packages**. The connected sellers' `granted_scopes` (shown on the Accounts page) must include the product and promotion scopes. If a scope is added to the app later, sellers have to re-authorize with **Connect account** to grant it.

## Sources

- [Partner Center: Products API overview](https://partner.tiktokshop.com/docv2/page/products-api-overview)
- [Partner Center: Node.js SDK guide (product search 202502)](https://partner.tiktokshop.com/docv2/page/integrate-node-js-sdk)
- [Partner Center: Get Shop Product Performance Detail (202509)](https://partner.tiktokshop.com/docv2/page/get-shop-product-performance-detail-202509)
- [Partner Center: Get Shop Product Performance List (202405)](https://partner.tiktokshop.com/docv2/page/get-shop-product-performance-list-202405)
- [Partner Center: Get Shop LIVE Performance List (202509)](https://partner.tiktokshop.com/docv2/page/get-shop-live-performance-list-202509)
- [Partner Center: Get Shop Video Performance List (202605)](https://partner.tiktokshop.com/docv2/page/get-shop-video-performance-list-202605)
- [Business API: GMV Max API reference](https://business-api.tiktok.com/portal/docs/gmv-max/v1.3)
- [Supermetrics: GMV Max creative-level reporting (item_id, product_impressions, product_clicks)](https://docs.supermetrics.com/docs/tiktok-ads-smart-ads-and-gmv-max-campaign-reporting-august-10-2026)
- [Partner Center: Get Shop SKU Performance List (202509)](https://partner.tiktokshop.com/docv2/page/get-shop-sku-performance-list-202509)
- [Partner Center: Get Shop Video Performance Details (202509)](https://partner.tiktokshop.com/docv2/page/get-shop-video-performance-details-202509)
- [Partner Center: Get Shop LIVE Minute Performance (202510)](https://partner.tiktokshop.com/docv2/page/get-shop-live-minute-performance-202510)
- [Partner Center: Get Shop Performance Per Hour (202510)](https://partner.tiktokshop.com/docv2/page/get-shop-performance-per-hour-202510)
- [Partner Center: Get Activity (promotion 202309)](https://partner.tiktokshop.com/docv2/page/650acd920fcef602bf36ee2b)
- [Partner Center: Search Coupons](https://partner.tiktokshop.com/docv2/page/6699dcdf115ebe02f841e4cd)
- [Momentiq: TikTok Shop Promotions API guide](https://bemomentiq.com/blog/tiktok-shop-promotions-api-guide) (third party)
- [Partner Center: Affiliate Seller API overview](https://partner.tiktokshop.com/docv2/page/affiliate-seller-api-overview)
- [Partner Center: Edit Open Collaboration Settings (202405)](https://partner.tiktokshop.com/docv2/page/edit-open-collaboration-settings-202405)
- [Partner Center: Generate Affiliate Product Promotion Link (202405)](https://partner.tiktokshop.com/docv2/page/generate-affiliate-product-promotion-link-202405)
- [TikTok for Developers: Affiliate APIs launch](https://developers.tiktok.com/blog/2024-tiktok-shop-affiliate-apis-launch-developer-opportunity)
- [Business API: Run a GMV Max campaign report](https://business-api.tiktok.com/portal/docs/run-a-gmv-max-campaign-report/v1.3)
- [Business API: Create Product GMV Max campaigns](https://business-api.tiktok.com/portal/docs/create-product-gmv-max-campaigns/v1.3)
- [Business API: API reference overview](https://business-api.tiktok.com/portal/docs/api-reference/v1.3)
