from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base, utcnow

JSONType = JSON().with_variant(JSONB(), "postgresql")
Money = Numeric(18, 2)
TS = DateTime(timezone=True)


class SellerAccount(Base):
    __tablename__ = "seller_accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    open_id: Mapped[str] = mapped_column(String(128), unique=True)
    seller_name: Mapped[str | None] = mapped_column(String(255))
    base_region: Mapped[str | None] = mapped_column(String(8))
    access_token_enc: Mapped[str] = mapped_column(Text)
    access_expires_at: Mapped[datetime] = mapped_column(TS)
    refresh_token_enc: Mapped[str] = mapped_column(Text)
    refresh_expires_at: Mapped[datetime | None] = mapped_column(TS)
    granted_scopes: Mapped[list | None] = mapped_column(JSONType)
    status: Mapped[str] = mapped_column(String(32), default="active")
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(TS, default=utcnow, onupdate=utcnow)

    shops: Mapped[list["Shop"]] = relationship(
        back_populates="account", lazy="selectin", cascade="all, delete-orphan", passive_deletes=True
    )


class Shop(Base):
    __tablename__ = "shops"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("seller_accounts.id", ondelete="CASCADE"))
    shop_id: Mapped[str] = mapped_column(String(64), unique=True)
    cipher: Mapped[str] = mapped_column(String(255))
    name: Mapped[str | None] = mapped_column(String(255))
    code: Mapped[str | None] = mapped_column(String(64))
    region: Mapped[str | None] = mapped_column(String(8))
    seller_type: Mapped[str | None] = mapped_column(String(32))
    currency: Mapped[str] = mapped_column(String(8))
    timezone: Mapped[str] = mapped_column(String(64))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_order_sync_at: Mapped[datetime | None] = mapped_column(TS)
    last_analytics_sync_at: Mapped[datetime | None] = mapped_column(TS)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)

    account: Mapped[SellerAccount] = relationship(back_populates="shops", lazy="joined")


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        Index("ix_orders_shop_paid", "shop_pk", "paid_time"),
        Index("ix_orders_shop_create", "shop_pk", "create_time"),
        Index("ix_orders_shop_update", "shop_pk", "update_time"),
    )

    order_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    shop_pk: Mapped[int] = mapped_column(ForeignKey("shops.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(32))
    create_time: Mapped[datetime] = mapped_column(TS)
    paid_time: Mapped[datetime | None] = mapped_column(TS)
    update_time: Mapped[datetime | None] = mapped_column(TS)
    currency: Mapped[str | None] = mapped_column(String(8))
    total_amount: Mapped[Decimal | None] = mapped_column(Money)
    sub_total: Mapped[Decimal | None] = mapped_column(Money)
    shipping_fee: Mapped[Decimal | None] = mapped_column(Money)
    seller_discount: Mapped[Decimal | None] = mapped_column(Money)
    platform_discount: Mapped[Decimal | None] = mapped_column(Money)
    original_total_product_price: Mapped[Decimal | None] = mapped_column(Money)
    buyer_user_id: Mapped[str | None] = mapped_column(String(64))
    buyer_region: Mapped[str | None] = mapped_column(String(16))
    units: Mapped[int] = mapped_column(Integer, default=0)
    raw: Mapped[dict | None] = mapped_column(JSONType)
    synced_at: Mapped[datetime] = mapped_column(TS, default=utcnow)


class OrderLineItem(Base):
    __tablename__ = "order_line_items"

    order_id: Mapped[str] = mapped_column(
        ForeignKey("orders.order_id", ondelete="CASCADE"), primary_key=True
    )
    line_item_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    product_id: Mapped[str | None] = mapped_column(String(64), index=True)
    sku_id: Mapped[str | None] = mapped_column(String(64))
    product_name: Mapped[str | None] = mapped_column(Text)
    sku_name: Mapped[str | None] = mapped_column(Text)
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    sale_price: Mapped[Decimal | None] = mapped_column(Money)
    currency: Mapped[str | None] = mapped_column(String(8))


class ShopDailyMetric(Base):
    __tablename__ = "shop_daily_metrics"

    shop_pk: Mapped[int] = mapped_column(ForeignKey("shops.id", ondelete="CASCADE"), primary_key=True)
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    source: Mapped[str] = mapped_column(String(32), primary_key=True)
    gmv: Mapped[Decimal | None] = mapped_column(Money)
    orders: Mapped[int | None] = mapped_column(Integer)
    units: Mapped[int | None] = mapped_column(Integer)
    buyers: Mapped[int | None] = mapped_column(Integer)
    currency: Mapped[str | None] = mapped_column(String(8))
    raw: Mapped[dict | None] = mapped_column(JSONType)
    synced_at: Mapped[datetime] = mapped_column(TS, default=utcnow)


class AnalyticsRevision(Base):
    """A changed analytics snapshot, retained to measure how quickly a day's GMV stabilizes."""

    __tablename__ = "analytics_revisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_pk: Mapped[int] = mapped_column(ForeignKey("shops.id", ondelete="CASCADE"))
    date: Mapped[date] = mapped_column(Date, index=True)
    gmv: Mapped[Decimal | None] = mapped_column(Money)
    orders: Mapped[int | None] = mapped_column(Integer)
    units: Mapped[int | None] = mapped_column(Integer)
    buyers: Mapped[int | None] = mapped_column(Integer)
    currency: Mapped[str | None] = mapped_column(String(8))
    raw: Mapped[dict | None] = mapped_column(JSONType)
    observed_at: Mapped[datetime] = mapped_column(TS, default=utcnow, index=True)


class OrderRevision(Base):
    """A changed order snapshot, retained for cancellation and refresh-analysis reports."""

    __tablename__ = "order_revisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_pk: Mapped[int] = mapped_column(ForeignKey("shops.id", ondelete="CASCADE"))
    order_id: Mapped[str] = mapped_column(String(64), index=True)
    previous_status: Mapped[str | None] = mapped_column(String(32))
    new_status: Mapped[str | None] = mapped_column(String(32))
    previous_total_amount: Mapped[Decimal | None] = mapped_column(Money)
    new_total_amount: Mapped[Decimal | None] = mapped_column(Money)
    previous_units: Mapped[int | None] = mapped_column(Integer)
    new_units: Mapped[int | None] = mapped_column(Integer)
    previous_paid_time: Mapped[datetime | None] = mapped_column(TS)
    new_paid_time: Mapped[datetime | None] = mapped_column(TS)
    changed_fields: Mapped[list | None] = mapped_column(JSONType)
    observed_at: Mapped[datetime] = mapped_column(TS, default=utcnow, index=True)


class WebhookEvent(Base):
    __tablename__ = "webhook_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    notification_id: Mapped[str | None] = mapped_column(String(128), unique=True)
    type: Mapped[int | None] = mapped_column(Integer)
    shop_id: Mapped[str | None] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSONType)
    received_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    processed_at: Mapped[datetime | None] = mapped_column(TS)
    error: Mapped[str | None] = mapped_column(Text)


class SyncRun(Base):
    __tablename__ = "sync_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job: Mapped[str] = mapped_column(String(64), index=True)
    shop_pk: Mapped[int | None] = mapped_column(ForeignKey("shops.id", ondelete="CASCADE"))
    started_at: Mapped[datetime] = mapped_column(TS, default=utcnow, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(TS)
    status: Mapped[str] = mapped_column(String(16), default="running")
    items: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)


class AppSetting(Base):
    """Runtime-editable settings (e.g. order sync interval), overriding .env defaults."""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict | int | str | None] = mapped_column(JSONType)
    updated_at: Mapped[datetime] = mapped_column(TS, default=utcnow, onupdate=utcnow)


class User(Base):
    """Dashboard user stored in the database for login/signup authentication."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str | None] = mapped_column(String(255))
    password_hash: Mapped[str] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(TS, default=utcnow, onupdate=utcnow)

    sessions: Mapped[list["UserSession"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )


class UserSession(Base):
    """Opaque bearer session tokens (stored as SHA-256 hashes)."""

    __tablename__ = "user_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(TS)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)

    user: Mapped[User] = relationship(back_populates="sessions", lazy="joined")
