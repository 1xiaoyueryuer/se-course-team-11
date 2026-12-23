"""Alembic 环境：共用共享包的迁移入口，只管理 analytics_service 自己的 schema。"""

from se_course_common.migration import run_migrations

from analytics_service.config import get_settings
from analytics_service.db import SCHEMA, metadata

run_migrations(
    metadata=metadata,
    database_url=get_settings().database_url,
    schema=SCHEMA,
)
