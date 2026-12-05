"""add agent state columns to the recommender session table

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

from migrations._schema import current_schema

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    s = current_schema()
    op.add_column(
        "session",
        sa.Column("tag_weights", pg.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        schema=s,
    )
    op.add_column(
        "session",
        sa.Column("asked_tags", pg.ARRAY(sa.Text()), nullable=False, server_default="{}"),
        schema=s,
    )
    op.add_column("session", sa.Column("pending_question", sa.Text(), nullable=True), schema=s)
    op.add_column("session", sa.Column("intent_text", sa.Text(), nullable=True), schema=s)
    op.add_column(
        "session",
        sa.Column("agent_questions", sa.Integer(), nullable=False, server_default="0"),
        schema=s,
    )


def downgrade() -> None:
    s = current_schema()
    for name in ("agent_questions", "intent_text", "pending_question", "asked_tags", "tag_weights"):
        op.drop_column("session", name, schema=s)
