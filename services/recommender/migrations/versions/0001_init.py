"""create recommender session tables

Revision ID: 0001
Revises:
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

S = "recommender"


def upgrade() -> None:
    op.create_table(
        "session",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("want_vec", pg.ARRAY(sa.Float(24)), nullable=True),
        sa.Column("required_tags", pg.ARRAY(sa.Text()), nullable=False, server_default="{}"),
        sa.Column("excluded_tags", pg.ARRAY(sa.Text()), nullable=False, server_default="{}"),
        sa.Column("preferred_tags", pg.ARRAY(sa.Text()), nullable=False, server_default="{}"),
        sa.Column("shown_dish_ids", pg.ARRAY(sa.Integer()), nullable=False, server_default="{}"),
        sa.Column("status", sa.Text(), nullable=False, server_default="active"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        schema=S,
    )
    op.create_table(
        "session_event",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", pg.UUID(as_uuid=True), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("payload", pg.JSONB(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        schema=S,
    )


def downgrade() -> None:
    op.drop_table("session_event", schema=S)
    op.drop_table("session", schema=S)
