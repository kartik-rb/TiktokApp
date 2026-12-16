"""Typed wrappers for the TikTok Shop endpoints we use. Versions live here (and in settings)."""

from collections.abc import AsyncIterator
from datetime import date
from typing import Any

from app.tiktok.client import TikTokClient

AUTH_VERSION = "202309"
ORDER_VERSION = "202309"


async def get_authorized_shops(client: TikTokClient, token: str) -> list[dict[str, Any]]:
    data = await client.request("GET", f"/authorization/{AUTH_VERSION}/shops", access_token=token)
    return list(data.get("shops") or [])


async def search_orders(
    client: TikTokClient,
    token: str,
    cipher: str,
    *,
    filters: dict[str, Any],
    page_size: int = 100,
    page_token: str | None = None,
    sort_field: str = "create_time",
    sort_order: str = "ASC",
) -> dict[str, Any]:
    params = {"page_size": page_size, "sort_field": sort_field, "sort_order": sort_order, "page_token": page_token}
    return await client.request(
        "POST",
        f"/order/{ORDER_VERSION}/orders/search",
        access_token=token,
        shop_cipher=cipher,
        params=params,
        body=filters,
    )


async def iter_orders(
    client: TikTokClient,
    token: str,
    cipher: str,
    *,
    filters: dict[str, Any],
    sort_field: str = "create_time",
    page_size: int = 100,
) -> AsyncIterator[list[dict[str, Any]]]:
    """Yield pages of orders until next_page_token is exhausted."""
    page_token: str | None = None
    while True:
        data = await search_orders(
            client, token, cipher, filters=filters, page_size=page_size, page_token=page_token, sort_field=sort_field
        )
        orders = data.get("orders") or []
        if orders:
            yield orders
        page_token = data.get("next_page_token") or None
        if not page_token or not orders:
            return


async def get_order_detail(client: TikTokClient, token: str, cipher: str, ids: list[str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for i in range(0, len(ids), 50):
        data = await client.request(
            "GET",
            f"/order/{ORDER_VERSION}/orders",
            access_token=token,
            shop_cipher=cipher,
            params={"ids": ",".join(ids[i : i + 50])},
        )
        out.extend(data.get("orders") or [])
    return out


async def get_shop_performance(
    client: TikTokClient,
    token: str,
    cipher: str,
    *,
    version: str,
    start_date: date,
    end_date_exclusive: date,
    granularity: str = "1D",
    currency: str = "LOCAL",
) -> dict[str, Any]:
    return await client.request(
        "GET",
        f"/analytics/{version}/shop/performance",
        access_token=token,
        shop_cipher=cipher,
        params={
            "start_date_ge": start_date.isoformat(),
            "end_date_lt": end_date_exclusive.isoformat(),
            "granularity": granularity,
            "currency": currency,
        },
    )
