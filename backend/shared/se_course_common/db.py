"""数据库会话：每个服务连同一个库、用只属于自己的 schema 与账号。

连接时把 ``search_path`` 固定为本服务 schema，因此未限定表名的查询也只落在自己的 schema；
跨 schema 访问不是靠约定，而是被数据库权限拒绝（见 deploy/postgres/init-databases.sh）。
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager

from sqlalchemy import MetaData, create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

DEFAULT_STATEMENT_TIMEOUT_MS = 15_000


class Database:
    def __init__(
        self,
        *,
        database_url: str,
        schema: str,
        pool_size: int = 5,
        max_overflow: int = 5,
        statement_timeout_ms: int = DEFAULT_STATEMENT_TIMEOUT_MS,
        echo: bool = False,
    ) -> None:
        self.schema = schema
        self.metadata = MetaData(schema=schema)
        options = f"-c search_path={schema} -c statement_timeout={statement_timeout_ms}"
        self.engine: Engine = create_engine(
            database_url,
            pool_size=pool_size,
            max_overflow=max_overflow,
            pool_pre_ping=True,
            connect_args={"options": options},
            echo=echo,
        )
        self._session_factory = sessionmaker(
            bind=self.engine, autoflush=False, expire_on_commit=False
        )

    def new_session(self) -> Session:
        """新建会话（调用方负责提交／回滚与关闭）。"""

        return self._session_factory()

    def check(self) -> None:
        """健康检查用的真实连通性验证。"""

        with self.engine.connect() as connection:
            connection.execute(text("SELECT 1"))

    @contextmanager
    def session_scope(self) -> Iterator[Session]:
        session = self._session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def dispose(self) -> None:
        self.engine.dispose()


def session_dependency(database: Database) -> Callable[[], Iterator[Session]]:
    """生成 FastAPI 依赖：请求结束提交，异常回滚。"""

    def dependency() -> Iterator[Session]:
        session = database.new_session()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    return dependency
