"""MF-08 unified multi-channel IntakeEvent table

Revision ID: 6d3e0f1a2b4c
Revises: 5c2d9e0f1a3b
Create Date: 2026-11-28 18:42:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "6d3e0f1a2b4c"
down_revision: Union[str, Sequence[str], None] = "5c2d9e0f1a3b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "intake_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("distributor_id", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("channel", sa.String(length=30), nullable=False),
        sa.Column("external_message_id", sa.String(length=128), nullable=True),
        sa.Column("sender_ref", sa.String(length=128), nullable=True),
        sa.Column("raw_payload_text", sa.Text(), nullable=True),
        sa.Column("extracted_text", sa.Text(), nullable=False),
        sa.Column("confidence", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("uncertain_fields_json", sa.Text(), nullable=True),
        sa.Column("processing_state", sa.String(length=30), nullable=False, server_default="RECEIVED"),
        sa.Column("draft_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["distributor_id"], ["distributors.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["draft_id"], ["order_drafts.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("distributor_id", "external_message_id", name="uq_distributor_intake_ext_msg_id"),
    )
    op.create_index("ix_intake_events_distributor_id", "intake_events", ["distributor_id"])
    op.create_index("ix_intake_events_user_id", "intake_events", ["user_id"])
    op.create_index("ix_intake_events_channel", "intake_events", ["channel"])
    op.create_index("ix_intake_events_external_message_id", "intake_events", ["external_message_id"])


def downgrade() -> None:
    op.drop_index("ix_intake_events_external_message_id", table_name="intake_events")
    op.drop_index("ix_intake_events_channel", table_name="intake_events")
    op.drop_index("ix_intake_events_user_id", table_name="intake_events")
    op.drop_index("ix_intake_events_distributor_id", table_name="intake_events")
    op.drop_table("intake_events")
