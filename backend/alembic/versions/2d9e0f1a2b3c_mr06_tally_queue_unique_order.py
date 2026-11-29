"""MR-06: Enforce unique TallyQueue row per order cleanly.

Revision ID: 2d9e0f1a2b3c
Revises: 1c8d9e0f1a2b
Create Date: 2026-11-29 14:00:00.000000
"""
from alembic import op
from sqlalchemy import text


revision = "2d9e0f1a2b3c"
down_revision = "1c8d9e0f1a2b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    dupes = conn.execute(
        text(
            """
            SELECT order_id, COUNT(*) AS cnt
            FROM tally_queue
            GROUP BY order_id
            HAVING COUNT(*) > 1
            """
        )
    ).fetchall()
    if dupes:
        raise RuntimeError(
            f"Cannot apply uq_tally_queue_order_id cleanly; found duplicate TallyQueue rows for order_id(s): "
            f"{[(r[0], r[1]) for r in dupes[:10]]}. Reconcile duplicates explicitly before migrating."
        )

    with op.batch_alter_table("tally_queue") as batch_op:
        batch_op.create_unique_constraint("uq_tally_queue_order_id", ["order_id"])


def downgrade() -> None:
    with op.batch_alter_table("tally_queue") as batch_op:
        batch_op.drop_constraint("uq_tally_queue_order_id", type_="unique")
