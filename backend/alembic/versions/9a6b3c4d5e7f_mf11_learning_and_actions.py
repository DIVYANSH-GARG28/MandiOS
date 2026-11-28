"""MF-11 learned_aliases and whatsapp_action_tokens tables

Revision ID: 9a6b3c4d5e7f
Revises: 8f5a2b3c4d6e
Create Date: 2026-11-28 18:52:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "9a6b3c4d5e7f"
down_revision: Union[str, Sequence[str], None] = "8f5a2b3c4d6e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "learned_aliases",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("distributor_id", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("entity_type", sa.String(length=20), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("phrase_normalized", sa.String(length=180), nullable=False),
        sa.Column("context_customer_id", sa.Integer(), nullable=True),
        sa.Column("source", sa.String(length=40), nullable=False),
        sa.Column("confidence_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="ACTIVE"),
        sa.Column("conflict_note", sa.Text(), nullable=True),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["distributor_id"], ["distributors.id"]),
        sa.ForeignKeyConstraint(["context_customer_id"], ["customers.id"]),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "distributor_id",
            "entity_type",
            "phrase_normalized",
            "context_customer_id",
            "entity_id",
            name="uq_learned_alias_binding",
        ),
    )
    op.create_index("ix_learned_aliases_distributor_id", "learned_aliases", ["distributor_id"])
    op.create_index("ix_learned_aliases_entity_type", "learned_aliases", ["entity_type"])
    op.create_index("ix_learned_aliases_entity_id", "learned_aliases", ["entity_id"])
    op.create_index("ix_learned_aliases_phrase_normalized", "learned_aliases", ["phrase_normalized"])
    op.create_index("ix_learned_aliases_status", "learned_aliases", ["status"])

    op.create_table(
        "whatsapp_action_tokens",
        sa.Column("jti", sa.String(length=64), nullable=False),
        sa.Column("distributor_id", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("action_type", sa.String(length=30), nullable=False),
        sa.Column("target_id", sa.String(length=64), nullable=False),
        sa.Column("used_at", sa.DateTime(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["distributor_id"], ["distributors.id"]),
        sa.PrimaryKeyConstraint("jti"),
    )
    op.create_index("ix_whatsapp_action_tokens_distributor_id", "whatsapp_action_tokens", ["distributor_id"])


def downgrade() -> None:
    op.drop_index("ix_whatsapp_action_tokens_distributor_id", table_name="whatsapp_action_tokens")
    op.drop_table("whatsapp_action_tokens")

    op.drop_index("ix_learned_aliases_status", table_name="learned_aliases")
    op.drop_index("ix_learned_aliases_phrase_normalized", table_name="learned_aliases")
    op.drop_index("ix_learned_aliases_entity_id", table_name="learned_aliases")
    op.drop_index("ix_learned_aliases_entity_type", table_name="learned_aliases")
    op.drop_index("ix_learned_aliases_distributor_id", table_name="learned_aliases")
    op.drop_table("learned_aliases")
