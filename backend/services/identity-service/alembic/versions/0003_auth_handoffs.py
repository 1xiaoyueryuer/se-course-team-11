"""统一登录入口的一次性授权码。

Revision ID: 0003_auth_handoffs
Revises: 0002_users
"""

import sqlalchemy as sa
from alembic import op

revision = "0003_auth_handoffs"
down_revision = "0002_users"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "auth_handoffs",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("user_agent", sa.String(length=128), nullable=True),
        sa.CheckConstraint(
            "role IN ('student', 'staff', 'admin')", name="ck_auth_handoffs_role"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["identity.users.id"], name="fk_auth_handoffs_user", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code_hash"),
    )
    op.create_index("ix_auth_handoffs_expires_at", "auth_handoffs", ["expires_at"])
    op.create_index("ix_auth_handoffs_user_id", "auth_handoffs", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_auth_handoffs_user_id", table_name="auth_handoffs")
    op.drop_index("ix_auth_handoffs_expires_at", table_name="auth_handoffs")
    op.drop_table("auth_handoffs")
