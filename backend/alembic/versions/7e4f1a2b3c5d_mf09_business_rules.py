"""MF-09 tenant business_rules policy table and policy-snapshot approval fields

Revision ID: 7e4f1a2b3c5d
Revises: 6d3e0f1a2b4c
Create Date: 2026-11-28 18:45:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "7e4f1a2b3c5d"
down_revision: Union[str, Sequence[str], None] = "6d3e0f1a2b4c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "business_rules",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("distributor_id", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("routine_max_order_amount", sa.Numeric(precision=12, scale=2), nullable=False, server_default="100000.00"),
        sa.Column("allowed_routine_tiers", sa.String(length=40), nullable=False, server_default="A,B"),
        sa.Column("credit_breach_requires_approval", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("max_discount_pct", sa.Numeric(precision=5, scale=2), nullable=False, server_default="5.00"),
        sa.Column("allow_partial_fulfillment", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("approval_expiry_hours", sa.Integer(), nullable=False, server_default="24"),
        sa.Column("max_stock_age_hours", sa.Integer(), nullable=False, server_default="168"),
        sa.Column("updated_by_id", sa.Integer(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["distributor_id"], ["distributors.id"]),
        sa.ForeignKeyConstraint(["updated_by_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("distributor_id", name="uq_distributor_business_rule"),
    )
    op.create_index("ix_business_rules_distributor_id", "business_rules", ["distributor_id"])

    with op.batch_alter_table("approval_requests") as batch_op:
        batch_op.add_column(sa.Column("policy_version", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("policy_snapshot_json", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("expires_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("approval_requests") as batch_op:
        batch_op.drop_column("expires_at")
        batch_op.drop_column("policy_snapshot_json")
        batch_op.drop_column("policy_version")

    op.drop_index("ix_business_rules_distributor_id", table_name="business_rules")
    op.drop_table("business_rules")
