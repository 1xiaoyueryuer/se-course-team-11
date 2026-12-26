"""登录失败计数与临时锁定。

Revision ID: 0004_login_guards
Revises: 0003_auth_handoffs
"""

import sqlalchemy as sa
from alembic import op

revision = "0004_login_guards"
down_revision = "0003_auth_handoffs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "login_guards",
        sa.Column("username_key", sa.String(length=64), nullable=False),
        sa.Column("failed_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("first_failed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("username_key", name="pk_login_guards"),
    )


def downgrade() -> None:
    op.drop_table("login_guards")
