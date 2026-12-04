"""add dish.photo_credit_url

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

S = "catalog"


def _schema() -> str:
    """Schema name after env.py's schema_translate_map (alembic's ALTER DDL ignores the map)."""
    translate = op.get_bind().get_execution_options().get("schema_translate_map") or {}
    return translate.get(S, S)


def upgrade() -> None:
    op.add_column("dish", sa.Column("photo_credit_url", sa.Text(), nullable=True), schema=_schema())


def downgrade() -> None:
    op.drop_column("dish", "photo_credit_url", schema=_schema())
