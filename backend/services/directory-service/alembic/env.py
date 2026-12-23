"""Alembic 环境：共用共享包的迁移入口，只管理 directory_service 自己的 schema。"""

from se_course_common.migration import run_migrations

from directory_service.config import get_settings
from directory_service.db import SCHEMA, metadata

run_migrations(
    metadata=metadata,
    database_url=get_settings().database_url,
    schema=SCHEMA,
)
