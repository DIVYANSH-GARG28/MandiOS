"""MF-04 financial integrity: Customer.version and Order.payload_hash

Revision ID: 4b1c8d9e0f2a
Revises: 3a9b7c5d1e2f
Create Date: 2026-11-28 18:22:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "4b1c8d9e0f2a"
down_revision: Union[str, Sequence[str], None] = "3a9b7c5d1e2f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("customers") as batch_op:
        batch_op.add_column(sa.Column("version", sa.Integer(), nullable=False, server_default="1"))

    with op.batch_alter_table("orders") as batch_op:
        batch_op.add_column(sa.Column("payload_hash", sa.String(length=64), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("orders") as batch_op:
        batch_op.drop_column("payload_hash")

    with op.batch_alter_table("customers") as batch_op:
        batch_op.drop_column("version")
