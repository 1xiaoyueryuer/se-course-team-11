"""幂等键：格式校验、请求指纹与幂等记录存取。

需求规格 §5.1：所有写请求接受 ``Idempotency-Key``；同一用户＋同一键重复提交只返回首次结果，
同一键用于不同请求内容返回 409。记录表建在各服务自己的 schema（``idempotency_records``），
由该服务的基线迁移创建；只读服务（analytics）不建该表。
"""

import hashlib
import json
import logging
from collections.abc import Callable
from typing import Annotated, Any

from fastapi import Header
from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    UniqueConstraint,
    delete,
    func,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from se_course_common.errors import AppError, ErrorCode

logger = logging.getLogger(__name__)

IDEMPOTENCY_HEADER = "Idempotency-Key"
TABLE_NAME = "idempotency_records"
MIN_KEY_LENGTH = 8
MAX_KEY_LENGTH = 128

# 幂等记录保留期：过期后允许同一键再次提交（由调用方按需清理）。
RETENTION_DAYS = 30


def idempotency_table(schema: str, metadata: MetaData | None = None) -> Table:
    """返回该 schema 下的幂等记录表定义（用于建表迁移与读写）。

    传入服务的 ``metadata`` 时同时登记到该元数据，便于迁移自动比对。
    """

    metadata = metadata if metadata is not None else MetaData()
    return Table(
        TABLE_NAME,
        metadata,
        Column("id", BigInteger, primary_key=True, autoincrement=True),
        Column("scope", String(64), nullable=False),
        Column("user_id", BigInteger, nullable=False),
        Column("idempotency_key", String(MAX_KEY_LENGTH), nullable=False),
        Column("request_fingerprint", String(64), nullable=False),
        Column("status_code", Integer, nullable=False),
        Column("response_body", JSONB, nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        UniqueConstraint(
            "scope", "user_id", "idempotency_key", name=f"uq_{TABLE_NAME}_scope_user_key"
        ),
        Index(f"ix_{TABLE_NAME}_created_at", "created_at"),
        schema=schema,
    )


def parse_idempotency_key(value: str | None) -> str | None:
    """校验幂等键；缺省返回 ``None``（该请求不做幂等保护）。"""

    if value is None:
        return None
    key = value.strip()
    if not key:
        return None
    invalid = (
        len(key) < MIN_KEY_LENGTH
        or len(key) > MAX_KEY_LENGTH
        or not all(33 <= ord(char) <= 126 for char in key)
    )
    if invalid:
        raise AppError(
            ErrorCode.IDEMPOTENCY_KEY_INVALID,
            field_errors={
                IDEMPOTENCY_HEADER: (
                    f"幂等键须为 {MIN_KEY_LENGTH}—{MAX_KEY_LENGTH} 位可见 ASCII 字符"
                )
            },
        )
    return key


def idempotency_key_dependency(
    header: Annotated[str | None, Header(alias=IDEMPOTENCY_HEADER)] = None,
) -> str | None:
    return parse_idempotency_key(header)


def fingerprint(payload: Any) -> str:
    """请求内容指纹：用于判断同一键是否被复用于不同请求。"""

    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class IdempotencyStore:
    """在调用方事务内读写幂等记录。

    典型用法：写接口在事务开始时调用 :meth:`replay`，命中历史则直接返回存储的响应；
    业务写入与 :meth:`record` 在同一事务提交，保证“首次结果”与业务结果一致。
    """

    def __init__(self, session: Session, *, schema: str, scope: str) -> None:
        self._session = session
        self._table = idempotency_table(schema)
        self._scope = scope

    def replay(self, *, user_id: int, key: str, request_fingerprint: str) -> dict | None:
        row = self._session.execute(
            select(
                self._table.c.request_fingerprint,
                self._table.c.status_code,
                self._table.c.response_body,
            ).where(
                self._table.c.scope == self._scope,
                self._table.c.user_id == user_id,
                self._table.c.idempotency_key == key,
            )
        ).first()
        if row is None:
            return None
        if row.request_fingerprint != request_fingerprint:
            raise AppError(ErrorCode.IDEMPOTENCY_CONFLICT)
        return {"status_code": int(row.status_code), "body": row.response_body}

    def record(
        self,
        *,
        user_id: int,
        key: str,
        request_fingerprint: str,
        status_code: int,
        response_body: dict,
    ) -> None:
        try:
            self._session.execute(
                self._table.insert().values(
                    scope=self._scope,
                    user_id=user_id,
                    idempotency_key=key,
                    request_fingerprint=request_fingerprint,
                    status_code=status_code,
                    response_body=response_body,
                )
            )
        except IntegrityError as exc:
            self._session.rollback()
            raise AppError(
                ErrorCode.IDEMPOTENCY_CONFLICT, "同一幂等键的请求正在处理中，请稍后重试"
            ) from exc

    def purge_expired(self) -> int:
        """清理超过保留期的记录（由运维或后台任务调用）。"""

        result = self._session.execute(
            delete(self._table).where(
                self._table.c.created_at < func.now() - text(f"interval '{RETENTION_DAYS} days'")
            )
        )
        self._session.commit()
        return int(result.rowcount or 0)


def run_idempotent_write(
    *,
    session: Session,
    schema: str,
    scope: str,
    user_id: int,
    key: str | None,
    payload: Any,
    action: Callable[[], dict],
    status_code: int = 200,
) -> tuple[int, dict]:
    """执行一次写操作，并在提供幂等键时复用首次结果。

    ``action`` 只做写入并返回可直接返回的响应体，**不要自行提交**；本函数在写入幂等记录后
    统一提交，使业务写入与幂等记录在同一事务落库。提交失败会抛出异常，调用方据此返回错误，
    不会出现“响应成功但没保存”。
    """

    if key is None:
        body = action()
        session.commit()
        return status_code, body
    store = IdempotencyStore(session, schema=schema, scope=scope)
    request_fingerprint = fingerprint(payload)
    replay = store.replay(user_id=user_id, key=key, request_fingerprint=request_fingerprint)
    if replay is not None:
        return int(replay["status_code"]), dict(replay["body"])
    body = action()
    store.record(
        user_id=user_id,
        key=key,
        request_fingerprint=request_fingerprint,
        status_code=status_code,
        response_body=body,
    )
    session.commit()
    return status_code, body
