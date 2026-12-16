"""Account / shop management: enable or disable shops, re-discover shops, disconnect an account."""

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Order, OrderLineItem, SellerAccount, Shop, ShopDailyMetric, SyncRun


async def delete_account(session: AsyncSession, account: SellerAccount) -> int:
    """Remove an account, its shops and all their synced data. Returns the number of shops removed.

    Rows are deleted explicitly instead of relying on ON DELETE CASCADE, because SQLite does not
    enforce foreign keys unless PRAGMA foreign_keys is on.
    """
    shop_pks = list((await session.execute(select(Shop.id).where(Shop.account_id == account.id))).scalars())
    if shop_pks:
        order_ids = select(Order.order_id).where(Order.shop_pk.in_(shop_pks))
        await session.execute(delete(OrderLineItem).where(OrderLineItem.order_id.in_(order_ids)))
        await session.execute(delete(Order).where(Order.shop_pk.in_(shop_pks)))
        await session.execute(delete(ShopDailyMetric).where(ShopDailyMetric.shop_pk.in_(shop_pks)))
        await session.execute(delete(SyncRun).where(SyncRun.shop_pk.in_(shop_pks)))
        await session.execute(delete(Shop).where(Shop.id.in_(shop_pks)))
    await session.execute(delete(SellerAccount).where(SellerAccount.id == account.id))
    await session.commit()
    return len(shop_pks)
