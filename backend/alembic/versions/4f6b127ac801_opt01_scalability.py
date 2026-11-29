"""OPT-01 tenant-scoped query indexes and durable order numbering."""

import re

from alembic import op
import sqlalchemy as sa

revision = "4f6b127ac801"
down_revision = "2d9e0f1a2b3c"
branch_labels = None
depends_on = None

INDEXES = {
    "inventory": (
        ("ix_inventory_tenant_warehouse_id", ("distributor_id", "warehouse_id", "id")),
    ),
    "products": (
        ("ix_products_tenant_active_id", ("distributor_id", "is_active", "id")),
        ("ix_products_tenant_active_watts", ("distributor_id", "is_active", "wattage")),
    ),
    "customers": (
        ("ix_customers_tenant_active_name_id", ("distributor_id", "is_active", "name", "id")),
    ),
    "orders": (
        ("ix_orders_tenant_status_id", ("distributor_id", "status", "id")),
        ("ix_orders_tenant_customer_id", ("distributor_id", "customer_id", "id")),
        ("ix_orders_tenant_warehouse_id", ("distributor_id", "warehouse_id", "id")),
    ),
    "order_items": (
        ("ix_order_items_order_product", ("order_id", "product_id")),
    ),
    "approval_requests": (
        ("ix_approvals_tenant_status_id", ("distributor_id", "status", "id")),
    ),
    "tally_queue": (
        ("ix_tally_tenant_status_id", ("distributor_id", "status", "id")),
        ("ix_tally_expired_lease", ("status", "lease_expires_at")),
    ),
    "order_drafts": (
        ("ix_drafts_tenant_user_status", ("distributor_id", "user_id", "status", "updated_at")),
    ),
    "order_session_events": (
        ("ix_events_tenant_draft", ("distributor_id", "draft_id")),
        ("ix_events_tenant_order", ("distributor_id", "order_id")),
    ),
}


def upgrade() -> None:
    op.add_column("distributors", sa.Column("next_order_number", sa.BigInteger(), nullable=False, server_default="1"))
    connection = op.get_bind()
    next_numbers = {}
    for distributor_id, number in connection.execute(sa.text("SELECT distributor_id, order_number FROM orders")):
        match = re.fullmatch(r"SO-2026-([0-9]{5,})", number)
        if match:
            next_numbers[distributor_id] = max(next_numbers.get(distributor_id, 1), int(match[1]) + 1)
    if next_numbers:
        connection.execute(
            sa.text("UPDATE distributors SET next_order_number = :number WHERE id = :did"),
            [{"did": did, "number": number} for did, number in next_numbers.items()],
        )
    for table, indexes in INDEXES.items():
        for name, columns in indexes:
            op.create_index(name, table, list(columns))


def downgrade() -> None:
    for table, indexes in INDEXES.items():
        for name, _ in indexes:
            op.drop_index(name, table_name=table)
    op.drop_column("distributors", "next_order_number")
