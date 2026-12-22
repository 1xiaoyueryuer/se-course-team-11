"""基线：建立本服务的幂等记录表

Revision ID: 0001_idempotency_records
Revises:
Create Date: 2026-12-23

平台级表（不属于业务功能）：写接口的 ``Idempotency-Key`` 记录，见
``se_course_common.idempotency``。业务表在各功能（F01—F06）的迁移中加入。
"""

from alembic import op

from se_course_common.idempotency import idempotency_table

revision = "0001_idempotency_records"
down_revision = None
branch_labels = None
depends_on = None

SCHEMA = "notification"


def upgrade() -> None:
    idempotency_table(SCHEMA).create(bind=op.get_bind())


def downgrade() -> None:
    idempotency_table(SCHEMA).drop(bind=op.get_bind())
