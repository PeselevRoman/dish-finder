"""add dish.photo_credit_url

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

from migrations._schema import current_schema

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

S = "catalog"


def upgrade() -> None:
    op.add_column(
        "dish", sa.Column("photo_credit_url", sa.Text(), nullable=True), schema=current_schema()
    )


def downgrade() -> None:
    op.drop_column("dish", "photo_credit_url", schema=current_schema())
