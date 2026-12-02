"""create catalog tables

Revision ID: 0001
Revises:
"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

S = "catalog"


def upgrade() -> None:
    op.create_table(
        "restaurant",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("cuisine", sa.Text(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default="true"),
        schema=S,
    )
    op.create_table(
        "dish",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "restaurant_id", sa.Integer(), sa.ForeignKey(f"{S}.restaurant.id"), nullable=False
        ),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("price", sa.Numeric(8, 2), nullable=False),
        sa.Column("embedding", sa.ARRAY(sa.REAL())),
        sa.Column("embedding_model", sa.Text()),
        sa.Column("photo_url", sa.Text()),
        sa.Column("photo_credit", sa.Text()),
        sa.Column("published", sa.Boolean(), nullable=False, server_default="false"),
        schema=S,
    )
    op.create_table(
        "dish_tag",
        sa.Column("dish_id", sa.Integer(), sa.ForeignKey(f"{S}.dish.id"), primary_key=True),
        sa.Column("group", sa.Text(), primary_key=True),
        sa.Column("value", sa.Text(), primary_key=True),
        schema=S,
    )


def downgrade() -> None:
    op.drop_table("dish_tag", schema=S)
    op.drop_table("dish", schema=S)
    op.drop_table("restaurant", schema=S)
