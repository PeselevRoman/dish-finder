"""create profile tables and demo user

Revision ID: 0001
Revises:
"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

S = "profile"


def upgrade() -> None:
    demo_user = op.create_table(
        "demo_user",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        schema=S,
    )
    op.create_table(
        "hard_pref",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey(f"{S}.demo_user.id"), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.UniqueConstraint("user_id", "type", "value"),
        schema=S,
    )
    op.create_table(
        "preferable",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey(f"{S}.demo_user.id"), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("weight", sa.Float(), nullable=False),
        sa.UniqueConstraint("user_id", "type", "value"),
        schema=S,
    )
    op.create_table(
        "order",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey(f"{S}.demo_user.id"), nullable=False),
        sa.Column("dish_id", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("mock", sa.Boolean(), nullable=False, server_default="false"),
        schema=S,
    )
    op.bulk_insert(demo_user, [{"id": 1}])


def downgrade() -> None:
    op.drop_table("order", schema=S)
    op.drop_table("preferable", schema=S)
    op.drop_table("hard_pref", schema=S)
    op.drop_table("demo_user", schema=S)
