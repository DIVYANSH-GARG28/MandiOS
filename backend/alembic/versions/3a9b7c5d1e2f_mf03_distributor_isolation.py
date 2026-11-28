"""MF-03 distributor isolation: distributors table and tenant-scoped foreign keys/constraints

Revision ID: 3a9b7c5d1e2f
Revises: 2f8a9c1e3b4d
Create Date: 2026-11-28 18:12:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = '3a9b7c5d1e2f'
down_revision: Union[str, Sequence[str], None] = '2f8a9c1e3b4d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if 'distributors' not in tables:
        op.create_table(
            'distributors',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('code', sa.String(length=40), nullable=False),
            sa.Column('name', sa.String(length=150), nullable=False),
            sa.Column('city', sa.String(length=80), nullable=True),
            sa.Column('state', sa.String(length=80), nullable=True),
            sa.Column('gstin', sa.String(length=20), nullable=True),
            sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint('id'),
        )
        op.create_index(op.f('ix_distributors_code'), 'distributors', ['code'], unique=True)
        op.create_index(op.f('ix_distributors_id'), 'distributors', ['id'], unique=False)

    # Ensure default distributor id=1 exists to backfill pre-existing records without data loss
    existing_dist = bind.execute(sa.text("SELECT id FROM distributors WHERE id = 1")).fetchone()
    if not existing_dist:
        bind.execute(
            sa.text(
                "INSERT INTO distributors (id, code, name, city, state, is_active) "
                "VALUES (1, 'DELHI-NCR-01', 'Delhi NCR Primary Distributor', 'Delhi NCR', 'Delhi', :active)"
            ),
            {"active": True},
        )
        if bind.dialect.name == "postgresql":
            bind.execute(
                sa.text("SELECT setval(pg_get_serial_sequence('distributors', 'id'), COALESCE((SELECT MAX(id) FROM distributors), 1))")
            )

    tenant_tables = [
        'users', 'warehouses', 'customers', 'products', 'inventory',
        'orders', 'approval_requests', 'tally_queue', 'audit_logs'
    ]
    for tbl in tenant_tables:
        cols = {c['name'] for c in inspector.get_columns(tbl)}
        if 'distributor_id' not in cols:
            op.add_column(tbl, sa.Column('distributor_id', sa.Integer(), nullable=False, server_default='1'))
            op.create_index(op.f(f'ix_{tbl}_distributor_id'), tbl, ['distributor_id'], unique=False)

    # Replace single-column unique indexes with distributor-scoped unique constraints where applicable
    existing_indexes = {tbl: {idx['name']: idx for idx in inspector.get_indexes(tbl)} for tbl in ['users', 'warehouses', 'customers', 'products', 'orders']}

    if 'ix_users_username' in existing_indexes['users'] and existing_indexes['users']['ix_users_username'].get('unique'):
        op.drop_index('ix_users_username', table_name='users')
        op.create_index('ix_users_username', 'users', ['username'], unique=False)
    with op.batch_alter_table('users') as batch_op:
        batch_op.create_unique_constraint('uq_distributor_username', ['distributor_id', 'username'])

    if 'ix_warehouses_code' in existing_indexes['warehouses'] and existing_indexes['warehouses']['ix_warehouses_code'].get('unique'):
        op.drop_index('ix_warehouses_code', table_name='warehouses')
        op.create_index('ix_warehouses_code', 'warehouses', ['code'], unique=False)
    with op.batch_alter_table('warehouses') as batch_op:
        batch_op.create_unique_constraint('uq_distributor_warehouse_code', ['distributor_id', 'code'])

    if 'ix_customers_code' in existing_indexes['customers'] and existing_indexes['customers']['ix_customers_code'].get('unique'):
        op.drop_index('ix_customers_code', table_name='customers')
        op.create_index('ix_customers_code', 'customers', ['code'], unique=False)
    with op.batch_alter_table('customers') as batch_op:
        batch_op.create_unique_constraint('uq_distributor_customer_code', ['distributor_id', 'code'])

    if 'ix_products_sku' in existing_indexes['products'] and existing_indexes['products']['ix_products_sku'].get('unique'):
        op.drop_index('ix_products_sku', table_name='products')
        op.create_index('ix_products_sku', 'products', ['sku'], unique=False)
    with op.batch_alter_table('products') as batch_op:
        batch_op.create_unique_constraint('uq_distributor_product_sku', ['distributor_id', 'sku'])

    if 'ix_orders_order_number' in existing_indexes['orders'] and existing_indexes['orders']['ix_orders_order_number'].get('unique'):
        op.drop_index('ix_orders_order_number', table_name='orders')
        op.create_index('ix_orders_order_number', 'orders', ['order_number'], unique=False)
    # Rebuild orders table via batch_alter_table to drop single-column unique constraint on idempotency_key
    order_uqs = [
        uc["name"]
        for uc in inspector.get_unique_constraints("orders")
        if uc.get("name") and uc.get("column_names") == ["idempotency_key"]
    ]
    with op.batch_alter_table('orders') as batch_op:
        for uq_name in order_uqs:
            batch_op.drop_constraint(uq_name, type_='unique')
        batch_op.alter_column('idempotency_key', existing_type=sa.String(length=64), nullable=True)
        batch_op.create_unique_constraint('uq_distributor_order_number', ['distributor_id', 'order_number'])
        batch_op.create_unique_constraint('uq_distributor_idempotency_key', ['distributor_id', 'idempotency_key'])


def downgrade() -> None:
    for tbl, cname in [
        ('orders', 'uq_distributor_idempotency_key'),
        ('orders', 'uq_distributor_order_number'),
        ('products', 'uq_distributor_product_sku'),
        ('customers', 'uq_distributor_customer_code'),
        ('warehouses', 'uq_distributor_warehouse_code'),
        ('users', 'uq_distributor_username'),
    ]:
        with op.batch_alter_table(tbl) as batch_op:
            batch_op.drop_constraint(cname, type_='unique')

    for tbl in [
        'audit_logs', 'tally_queue', 'approval_requests', 'orders',
        'inventory', 'products', 'customers', 'warehouses', 'users'
    ]:
        op.drop_index(op.f(f'ix_{tbl}_distributor_id'), table_name=tbl)
        with op.batch_alter_table(tbl) as batch_op:
            batch_op.drop_column('distributor_id')

    op.drop_index(op.f('ix_distributors_id'), table_name='distributors')
    op.drop_index(op.f('ix_distributors_code'), table_name='distributors')
    op.drop_table('distributors')
