# 01 — Overview

## What we are building
An internal **TikTok Shop seller dashboard**. It pulls data from the TikTok Shop Partner (Open) API and shows:

- **Live GMV**: today's gross merchandise value, orders, AOV and units. It updates within seconds when webhooks are on and within about 2 minutes from polling.
- Today against yesterday at the same time, hour by hour.
- The 30-day daily GMV trend, using TikTok's official analytics numbers where available.
- Top products today and recent orders.
- Connected accounts and shops, token health, and sync status.

## Scope

| Version | Scope |
|---|---|
| **v1 (now)** | One seller account, one Southeast Asia country (ID / MY / TH / PH / VN / SG). Connected with a CLI script. Single admin-token access. |
| v2 | Many accounts and many countries. Aggregate GMV converted to a reporting currency (FX). Web-based connect flow. |
| v3 | LIVE-stream GMV, product and creator analytics, alerts (Slack/email), users and roles. |

Every table and API call is keyed by **account → shop** from day one, so v2 adds data rather than changing the schema.

## Glossary

| Term | Meaning |
|---|---|
| **App Key / App Secret** | Credentials of our Partner Center app. The secret signs every API request. |
| **Service ID** | The ID of our app's "service" in Partner Center. It is used to build the seller authorization link. |
| **auth_code** | A one-time code TikTok appends to our redirect URL after a seller approves. It expires quickly, so exchange it immediately. |
| **access_token / refresh_token** | Seller-level tokens. The access token lasts about 7 days. The refresh token lasts much longer and is used to get new access tokens. |
| **open_id** | A stable ID of the authorizing seller account. Our `seller_accounts` unique key. |
| **shop_id / shop_cipher** | A seller account can own several shops, for example one per country. Shop-level APIs need `shop_cipher` as a query parameter. |
| **Region** | The shop's market (`ID`, `MY`, …). It decides currency and timezone. |
| **GMV** | Gross Merchandise Value. See [06-gmv-definition.md](06-gmv-definition.md) for our exact formula. |

## Documents
1. [01-overview.md](01-overview.md): this file
2. [02-tiktok-setup.md](02-tiktok-setup.md): Partner Center setup and connecting a shop
3. [03-architecture.md](03-architecture.md): components and data flow
4. [04-tiktok-api.md](04-tiktok-api.md): signing, tokens, and the endpoints we use
5. [05-data-model.md](05-data-model.md): database tables
6. [06-gmv-definition.md](06-gmv-definition.md): how GMV is calculated and reconciled
7. [07-roadmap.md](07-roadmap.md): what comes next
