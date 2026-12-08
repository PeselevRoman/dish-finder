"""add cuisine_photo

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op

from migrations._schema import current_schema

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "cuisine_photo",
        sa.Column("cuisine", sa.Text(), primary_key=True),
        sa.Column("photo_url", sa.Text(), nullable=False),
        sa.Column("photo_credit", sa.Text(), nullable=False),
        sa.Column("photo_credit_url", sa.Text(), nullable=False),
        schema=current_schema(),
    )


def downgrade() -> None:
    op.drop_table("cuisine_photo", schema=current_schema())
