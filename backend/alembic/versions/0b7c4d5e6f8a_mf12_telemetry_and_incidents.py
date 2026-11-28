"""MF-12 telemetry and incident management tables

Revision ID: 0b7c4d5e6f8a
Revises: 9a6b3c4d5e7f
Create Date: 2026-11-28 19:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0b7c4d5e6f8a"
down_revision: Union[str, Sequence[str], None] = "9a6b3c4d5e7f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "order_session_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("distributor_id", sa.Integer(), nullable=False),
        sa.Column("session_id", sa.String(length=80), nullable=True),
        sa.Column("draft_id", sa.String(length=64), nullable=True),
        sa.Column("order_id", sa.Integer(), nullable=True),
        sa.Column("intake_channel", sa.String(length=30), nullable=False),
        sa.Column("outcome", sa.String(length=30), nullable=False),
        sa.Column("routine_eligible_at_intake", sa.Boolean(), nullable=False),
        sa.Column("clarification_count", sa.Integer(), nullable=False),
        sa.Column("exception_count", sa.Integer(), nullable=False),
        sa.Column("processing_duration_ms", sa.Integer(), nullable=True),
        sa.Column("is_demo", sa.Boolean(), nullable=False),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["distributor_id"], ["distributors.id"]),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"]),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_order_session_events_distributor_id", "order_session_events", ["distributor_id"], unique=False)
    op.create_index("ix_order_session_events_session_id", "order_session_events", ["session_id"], unique=False)
    op.create_index("ix_order_session_events_draft_id", "order_session_events", ["draft_id"], unique=False)
    op.create_index("ix_order_session_events_order_id", "order_session_events", ["order_id"], unique=False)
    op.create_index("ix_order_session_events_intake_channel", "order_session_events", ["intake_channel"], unique=False)
    op.create_index("ix_order_session_events_outcome", "order_session_events", ["outcome"], unique=False)
    op.create_index("ix_order_session_events_is_demo", "order_session_events", ["is_demo"], unique=False)

    op.create_table(
        "incident_reports",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("distributor_id", sa.Integer(), nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=True),
        sa.Column("session_event_id", sa.Integer(), nullable=True),
        sa.Column("category", sa.String(length=40), nullable=False),
        sa.Column("severity", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("title", sa.String(length=180), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("resolution_notes", sa.Text(), nullable=True),
        sa.Column("reported_by_id", sa.Integer(), nullable=False),
        sa.Column("resolved_by_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["distributor_id"], ["distributors.id"]),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"]),
        sa.ForeignKeyConstraint(["session_event_id"], ["order_session_events.id"]),
        sa.ForeignKeyConstraint(["reported_by_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["resolved_by_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_incident_reports_distributor_id", "incident_reports", ["distributor_id"], unique=False)
    op.create_index("ix_incident_reports_order_id", "incident_reports", ["order_id"], unique=False)
    op.create_index("ix_incident_reports_status", "incident_reports", ["status"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_incident_reports_status", table_name="incident_reports")
    op.drop_index("ix_incident_reports_order_id", table_name="incident_reports")
    op.drop_index("ix_incident_reports_distributor_id", table_name="incident_reports")
    op.drop_table("incident_reports")
    op.drop_index("ix_order_session_events_is_demo", table_name="order_session_events")
    op.drop_index("ix_order_session_events_outcome", table_name="order_session_events")
    op.drop_index("ix_order_session_events_intake_channel", table_name="order_session_events")
    op.drop_index("ix_order_session_events_order_id", table_name="order_session_events")
    op.drop_index("ix_order_session_events_draft_id", table_name="order_session_events")
    op.drop_index("ix_order_session_events_session_id", table_name="order_session_events")
    op.drop_index("ix_order_session_events_distributor_id", table_name="order_session_events")
    op.drop_table("order_session_events")
