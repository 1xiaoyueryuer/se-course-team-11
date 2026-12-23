"""本服务的数据库会话与元数据。

连接使用本服务专用账号，``search_path`` 固定为 notification；
跨 schema 访问会被数据库权限拒绝（见 deploy/postgres/init-databases.sh）。
"""

from functools import lru_cache

from sqlalchemy import MetaData

from se_course_common.db import Database
from se_course_common.idempotency import idempotency_table
from notification_service.config import get_settings

SCHEMA = "notification"

# 本服务的全部表都登记在这份元数据上，供迁移比对。
metadata = MetaData(schema=SCHEMA)

# 平台级表：幂等键记录（由基线迁移创建）。
idempotency = idempotency_table(SCHEMA, metadata)


@lru_cache
def get_database() -> Database:
    return Database(database_url=get_settings().database_url, schema=SCHEMA)
