"""MF-02 auth security: pin_hash, token_version, revoked_tokens

Revision ID: 2f8a9c1e3b4d
Revises: 81d3024156bf
Create Date: 2026-11-28 18:06:45.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from argon2 import PasswordHasher

revision: str = '2f8a9c1e3b4d'
down_revision: Union[str, Sequence[str], None] = '81d3024156bf'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    user_cols = {c['name'] for c in inspector.get_columns('users')}

    if 'pin_hash' not in user_cols:
        op.add_column('users', sa.Column('pin_hash', sa.String(length=255), nullable=True))
    if 'token_version' not in user_cols:
        op.add_column('users', sa.Column('token_version', sa.Integer(), nullable=False, server_default='1'))

    # Hash any legacy plaintext PIN values using Argon2id
    if 'pin' in user_cols:
        ph = PasswordHasher()
        rows = bind.execute(sa.text("SELECT id, pin FROM users")).fetchall()
        for uid, raw_pin in rows:
            hashed = ph.hash(str(raw_pin or '0000'))
            bind.execute(
                sa.text("UPDATE users SET pin_hash = :ph WHERE id = :uid"),
                {"ph": hashed, "uid": uid},
            )
        with op.batch_alter_table('users') as batch_op:
            batch_op.alter_column('pin_hash', existing_type=sa.String(length=255), nullable=False)
            batch_op.drop_column('pin')

    tables = set(inspector.get_table_names())
    if 'revoked_tokens' not in tables:
        op.create_table(
            'revoked_tokens',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('jti', sa.String(length=64), nullable=False),
            sa.Column('expires_at', sa.DateTime(), nullable=False),
            sa.Column('revoked_at', sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint('id'),
        )
        op.create_index(op.f('ix_revoked_tokens_id'), 'revoked_tokens', ['id'], unique=False)
        op.create_index(op.f('ix_revoked_tokens_jti'), 'revoked_tokens', ['jti'], unique=True)


def downgrade() -> None:
    op.drop_index(op.f('ix_revoked_tokens_jti'), table_name='revoked_tokens')
    op.drop_index(op.f('ix_revoked_tokens_id'), table_name='revoked_tokens')
    op.drop_table('revoked_tokens')
    with op.batch_alter_table('users') as batch_op:
        batch_op.add_column(sa.Column('pin', sa.String(length=10), nullable=False, server_default='0000'))
        batch_op.drop_column('token_version')
        batch_op.drop_column('pin_hash')
