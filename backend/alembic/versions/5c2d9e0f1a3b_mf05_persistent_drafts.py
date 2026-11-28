"""MF-05 persistent multi-item OrderDraft table

Revision ID: 5c2d9e0f1a3b
Revises: 4b1c8d9e0f2a
Create Date: 2026-11-28 18:26:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "5c2d9e0f1a3b"
down_revision: Union[str, Sequence[str], None] = "4b1c8d9e0f2a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "order_drafts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("distributor_id", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("customer_id", sa.Integer(), nullable=True),
        sa.Column("warehouse_id", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="DRAFT"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("last_transcript", sa.Text(), nullable=True),
        sa.Column("converted_order_id", sa.Integer(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["distributor_id"], ["distributors.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"]),
        sa.ForeignKeyConstraint(["warehouse_id"], ["warehouses.id"]),
        sa.ForeignKeyConstraint(["converted_order_id"], ["orders.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_order_drafts_distributor_id", "order_drafts", ["distributor_id"])
    op.create_index("ix_order_drafts_user_id", "order_drafts", ["user_id"])
    op.create_index("ix_order_drafts_status", "order_drafts", ["status"])


def downgrade() -> None:
    op.drop_index("ix_order_drafts_status", table_name="order_drafts")
    op.drop_index("ix_order_drafts_user_id", table_name="order_drafts")
    op.drop_index("ix_order_drafts_distributor_id", table_name="order_drafts")
    op.drop_table("order_drafts")
