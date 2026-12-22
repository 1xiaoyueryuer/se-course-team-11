"""基线：只读投影服务暂无业务表

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-23

``analytics`` 是只读统计投影，M1 不建表；这里只建立版本基线，
使各服务的迁移命令与就绪检查一致。统计投影表在 F05 的迁移中加入。
"""

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
