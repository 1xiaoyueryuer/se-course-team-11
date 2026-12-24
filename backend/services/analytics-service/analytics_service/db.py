"""本服务的数据库会话与元数据。

连接使用本服务专用账号，``search_path`` 固定为 analytics；
跨 schema 访问会被数据库权限拒绝（见 deploy/postgres/init-databases.sh）。
"""

from functools import lru_cache

from sqlalchemy import BigInteger, Column, Date, DateTime, MetaData, SmallInteger, String, Table

from se_course_common.db import Database
from analytics_service.config import get_settings

SCHEMA = "analytics"

# 本服务的全部表都登记在这份元数据上，供迁移比对。
metadata = MetaData(schema=SCHEMA)

projection = Table(
    "consultation_projection",
    metadata,
    Column("id", BigInteger, primary_key=True, autoincrement=False),
    Column("status", String(16), nullable=False),
    Column("unit_id", BigInteger, nullable=False),
    Column("unit_name", String(128), nullable=False),
    Column("topic_id", BigInteger, nullable=False),
    Column("topic_name", String(128), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("closed_at", DateTime(timezone=True)),
    Column("first_reply_at", DateTime(timezone=True)),
    Column("first_reply_due", Date),
    Column("initial_rating", SmallInteger),
    Column("initial_at", DateTime(timezone=True)),
    Column("follow_up_rating", SmallInteger),
    Column("follow_up_at", DateTime(timezone=True)),
)


@lru_cache
def get_database() -> Database:
    return Database(database_url=get_settings().database_url, schema=SCHEMA)
