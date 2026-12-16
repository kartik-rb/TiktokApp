"""analytics and order revision audit

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-16 14:45:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "analytics_revisions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("shop_pk", sa.Integer(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("gmv", sa.Numeric(precision=18, scale=2), nullable=True),
        sa.Column("orders", sa.Integer(), nullable=True),
        sa.Column("units", sa.Integer(), nullable=True),
        sa.Column("buyers", sa.Integer(), nullable=True),
        sa.Column("currency", sa.String(length=8), nullable=True),
        sa.Column("raw", sa.JSON(), nullable=True),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["shop_pk"], ["shops.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_analytics_revisions_date", "analytics_revisions", ["date"], unique=False)
    op.create_index("ix_analytics_revisions_observed_at", "analytics_revisions", ["observed_at"], unique=False)

    op.create_table(
        "order_revisions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("shop_pk", sa.Integer(), nullable=False),
        sa.Column("order_id", sa.String(length=64), nullable=False),
        sa.Column("previous_status", sa.String(length=32), nullable=True),
        sa.Column("new_status", sa.String(length=32), nullable=True),
        sa.Column("previous_total_amount", sa.Numeric(precision=18, scale=2), nullable=True),
        sa.Column("new_total_amount", sa.Numeric(precision=18, scale=2), nullable=True),
        sa.Column("previous_units", sa.Integer(), nullable=True),
        sa.Column("new_units", sa.Integer(), nullable=True),
        sa.Column("previous_paid_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("new_paid_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("changed_fields", sa.JSON(), nullable=True),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["shop_pk"], ["shops.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_order_revisions_order_id", "order_revisions", ["order_id"], unique=False)
    op.create_index("ix_order_revisions_observed_at", "order_revisions", ["observed_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_order_revisions_observed_at", table_name="order_revisions")
    op.drop_index("ix_order_revisions_order_id", table_name="order_revisions")
    op.drop_table("order_revisions")
    op.drop_index("ix_analytics_revisions_observed_at", table_name="analytics_revisions")
    op.drop_index("ix_analytics_revisions_date", table_name="analytics_revisions")
    op.drop_table("analytics_revisions")
