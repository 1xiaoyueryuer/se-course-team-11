"""Alembic 公共环境：每个服务的 ``alembic/env.py`` 只调用本函数。

约定：每个服务自己的迁移目录与版本表，版本表落在本服务 schema；
``include_object`` 过滤掉非本 schema 的对象，避免误改其他服务的表。
"""

from alembic import context
from sqlalchemy import MetaData, create_engine, pool


def run_migrations(*, metadata: MetaData, database_url: str, schema: str) -> None:
    context.config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))

    def include_object(obj, name, type_, reflected, compare_to) -> bool:  # noqa: ANN001
        if type_ == "table":
            return getattr(obj, "schema", None) == schema
        return True

    def configure(**kwargs) -> None:  # noqa: ANN003
        context.configure(
            target_metadata=metadata,
            include_schemas=True,
            version_table_schema=schema,
            include_object=include_object,
            compare_type=True,
            **kwargs,
        )

    if context.is_offline_mode():
        configure(url=database_url, literal_binds=True, dialect_opts={"paramstyle": "named"})
        with context.begin_transaction():
            context.run_migrations()
        return

    engine = create_engine(database_url, poolclass=pool.NullPool)
    try:
        with engine.connect() as connection:
            configure(connection=connection)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()
