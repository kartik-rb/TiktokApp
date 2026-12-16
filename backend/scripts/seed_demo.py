"""Seed a DEMO shop with fake orders so the dashboard can be tried without TikTok credentials.

    python -m scripts.seed_demo            # create/refresh the demo shop (region ID, IDR)
    python -m scripts.seed_demo --remove   # delete the demo account and its data

The demo account has status='demo'. Scheduler jobs only process status='active' accounts, so they never
call TikTok for it. Remove it before connecting your real shop to keep the dashboard's default shop correct.
"""

import argparse
import asyncio
import random
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import delete, select

from app import db
from app.models import Order, OrderLineItem, SellerAccount, Shop, ShopDailyMetric, SyncRun
from app.services import sync

DEMO_OPEN_ID = "demo-open-id"
PRODUCTS = [("p1", "Brightening Serum 30ml", 129000), ("p2", "Hydrating Toner", 89000), ("p3", "Sunscreen SPF50", 75000),
            ("p4", "Lip Tint Set", 59000), ("p5", "Night Cream", 149000), ("p6", "Cleansing Balm", 99000)]
STATUSES = ["AWAITING_SHIPMENT"] * 4 + ["IN_TRANSIT"] * 3 + ["COMPLETED"] * 6 + ["CANCELLED", "UNPAID"]


async def remove(session) -> None:
    acc = (await session.execute(select(SellerAccount).where(SellerAccount.open_id == DEMO_OPEN_ID))).scalar_one_or_none()
    if acc:
        # SQLite doesn't enforce FK cascades by default, so delete children explicitly.
        for s in acc.shops:
            order_ids = select(Order.order_id).where(Order.shop_pk == s.id)
            await session.execute(delete(OrderLineItem).where(OrderLineItem.order_id.in_(order_ids)))
            await session.execute(delete(Order).where(Order.shop_pk == s.id))
            await session.execute(delete(ShopDailyMetric).where(ShopDailyMetric.shop_pk == s.id))
            await session.execute(delete(SyncRun).where(SyncRun.shop_pk == s.id))
        await session.delete(acc)
        await session.commit()


async def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--remove", action="store_true")
    p.add_argument("--days", type=int, default=30)
    args = p.parse_args()
    async with db.SessionLocal() as session:
        await remove(session)
        if args.remove:
            print("demo data removed")
            return
        now = db.utcnow()
        acc = SellerAccount(open_id=DEMO_OPEN_ID, seller_name="Demo Seller", base_region="ID", access_token_enc="-",
                            access_expires_at=now + timedelta(days=7), refresh_token_enc="-", status="demo")
        session.add(acc)
        await session.flush()
        shop = Shop(account_id=acc.id, shop_id="demo-shop", cipher="-", name="Demo Shop (ID)", region="ID",
                    currency="IDR", timezone="Asia/Jakarta", is_active=True, last_order_sync_at=now)
        session.add(shop)
        await session.commit()

        rng = random.Random(42)
        orders, n = [], 0
        start = now - timedelta(days=args.days)
        t = start
        while t < now:
            hour_local = (t.hour + 7) % 24
            rate = 0.2 if hour_local < 7 else 1.6 if 19 <= hour_local <= 22 else 0.9  # orders per 10 min
            if rng.random() < rate / 2:
                n += 1
                items = [rng.choice(PRODUCTS) for _ in range(rng.choice([1, 1, 1, 2, 3]))]
                total = sum(pr for _, _, pr in items)
                ts = int(t.timestamp())
                orders.append({
                    "id": f"demo{n:06d}", "status": rng.choice(STATUSES), "create_time": ts, "paid_time": ts + 30,
                    "update_time": ts + 60, "user_id": f"buyer{rng.randint(1, 4000)}",
                    "payment": {"currency": "IDR", "total_amount": str(total + 10000), "sub_total": str(total), "shipping_fee": "10000"},
                    "line_items": [{"id": f"demo{n:06d}-{i}", "product_id": pid, "product_name": name, "sale_price": str(pr)}
                                   for i, (pid, name, pr) in enumerate(items)],
                })
            t += timedelta(minutes=5)
        for i in range(0, len(orders), 200):
            await sync.upsert_orders(session, shop, orders[i : i + 200])
        await session.commit()
        print(f"demo shop #{shop.id} seeded with {len(orders)} orders over {args.days} days")
    await db.engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
