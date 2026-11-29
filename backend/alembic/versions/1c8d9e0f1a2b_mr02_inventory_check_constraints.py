"""MR-02: Enforce database CHECK constraints on inventory balances cleanly.

Revision ID: 1c8d9e0f1a2b
Revises: 0b7c4d5e6f8a
Create Date: 2026-11-29 13:02:00.000000
"""
from alembic import op
from sqlalchemy import text


revision = "1c8d9e0f1a2b"
down_revision = "0b7c4d5e6f8a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    invalid_rows = conn.execute(
        text(
            """
            SELECT id, distributor_id, product_id, warehouse_id, on_hand, reserved, damaged, blocked
            FROM inventory
            WHERE on_hand < 0
               OR reserved < 0
               OR damaged < 0
               OR blocked < 0
               OR on_hand < (damaged + blocked)
            """
        )
    ).fetchall()
    if invalid_rows:
        raise RuntimeError(
            f"Cannot apply inventory CHECK constraints cleanly; found {len(invalid_rows)} invalid historical row(s): "
            f"{[dict(r._mapping) for r in invalid_rows[:5]]}. Repair explicitly before migrating."
        )

    with op.batch_alter_table("inventory") as batch_op:
        batch_op.create_check_constraint("ck_inventory_on_hand_nonneg", "on_hand >= 0")
        batch_op.create_check_constraint("ck_inventory_reserved_nonneg", "reserved >= 0")
        batch_op.create_check_constraint("ck_inventory_damaged_nonneg", "damaged >= 0")
        batch_op.create_check_constraint("ck_inventory_blocked_nonneg", "blocked >= 0")
        batch_op.create_check_constraint(
            "ck_inventory_damaged_blocked_within_on_hand",
            "on_hand >= damaged + blocked",
        )


def downgrade() -> None:
    with op.batch_alter_table("inventory") as batch_op:
        batch_op.drop_constraint("ck_inventory_damaged_blocked_within_on_hand", type_="check")
        batch_op.drop_constraint("ck_inventory_blocked_nonneg", type_="check")
        batch_op.drop_constraint("ck_inventory_damaged_nonneg", type_="check")
        batch_op.drop_constraint("ck_inventory_reserved_nonneg", type_="check")
        batch_op.drop_constraint("ck_inventory_on_hand_nonneg", type_="check")
