"""平台级幂等表在真实数据库中的存取语义测试。

M1 还没有业务写接口，这里直接验证共享包的幂等记录存取：首次记录、重复返回首次结果、
同键不同内容返回 409，以及唯一约束在重复写入下的表现。每个用例自建自己的键与记录，
单独运行也成立。
"""

from __future__ import annotations

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from se_course_common.errors import AppError, ErrorCode
from se_course_common.idempotency import IdempotencyStore, fingerprint

SCOPE = "integration:create"


@pytest.fixture
def identity_sessions(platform):
    engine = sa.create_engine(platform.role_url("identity"), poolclass=NullPool)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    try:
        yield factory
    finally:
        engine.dispose()


def _store(session: Session) -> IdempotencyStore:
    return IdempotencyStore(session, schema="identity", scope=SCOPE)


def _record(
    factory,
    *,
    user_id: int,
    key: str,
    payload: dict,
    status_code: int = 201,
    response_body: dict | None = None,
) -> str:
    request_fingerprint = fingerprint(payload)
    with factory() as session:
        store = _store(session)
        assert store.replay(user_id=user_id, key=key, request_fingerprint=request_fingerprint) is None
        store.record(
            user_id=user_id,
            key=key,
            request_fingerprint=request_fingerprint,
            status_code=status_code,
            response_body=response_body or {"id": 1},
        )
        session.commit()
    return request_fingerprint


def test_first_write_then_replay_returns_first_result(identity_sessions) -> None:
    payload = {"title": "宿舍热水供应时间", "type": "complaint"}
    request_fingerprint = _record(
        identity_sessions,
        user_id=11,
        key="it-idempotency-replay-0001",
        payload=payload,
        response_body={"id": 42, "status": "submitted"},
    )

    with identity_sessions() as session:
        replayed = _store(session).replay(
            user_id=11, key="it-idempotency-replay-0001", request_fingerprint=request_fingerprint
        )
    assert replayed == {"status_code": 201, "body": {"id": 42, "status": "submitted"}}


def test_same_key_with_different_content_is_conflict(identity_sessions) -> None:
    _record(
        identity_sessions,
        user_id=21,
        key="it-idempotency-conflict-0001",
        payload={"title": "第一个标题"},
    )

    with identity_sessions() as session:
        with pytest.raises(AppError) as excinfo:
            _store(session).replay(
                user_id=21,
                key="it-idempotency-conflict-0001",
                request_fingerprint=fingerprint({"title": "另一个标题"}),
            )
    assert excinfo.value.code is ErrorCode.IDEMPOTENCY_CONFLICT
    assert excinfo.value.status_code == 409


def test_duplicate_insert_is_conflict_not_500(identity_sessions) -> None:
    request_fingerprint = _record(
        identity_sessions,
        user_id=31,
        key="it-idempotency-duplicate-0001",
        payload={"title": "重复写入"},
    )

    with identity_sessions() as session:
        with pytest.raises(AppError) as excinfo:
            _store(session).record(
                user_id=31,
                key="it-idempotency-duplicate-0001",
                request_fingerprint=request_fingerprint,
                status_code=201,
                response_body={"id": 99},
            )
    assert excinfo.value.code is ErrorCode.IDEMPOTENCY_CONFLICT
    assert excinfo.value.status_code == 409


def test_different_user_may_reuse_the_same_key(identity_sessions) -> None:
    key = "it-idempotency-shared-key-0001"
    payload = {"title": "第二个人用同一个键"}
    request_fingerprint = _record(
        identity_sessions, user_id=41, key=key, payload=payload, response_body={"id": 44}
    )

    with identity_sessions() as session:
        store = _store(session)
        assert store.replay(user_id=42, key=key, request_fingerprint=request_fingerprint) is None
        store.record(
            user_id=42,
            key=key,
            request_fingerprint=request_fingerprint,
            status_code=201,
            response_body={"id": 45},
        )
        session.commit()

    with identity_sessions() as session:
        replayed = _store(session).replay(
            user_id=42, key=key, request_fingerprint=request_fingerprint
        )
    assert replayed == {"status_code": 201, "body": {"id": 45}}


def test_other_service_schema_keeps_its_own_records(platform) -> None:
    """各服务幂等表互不影响：identity 写入的记录不出现在 consultation 的计数里。

    M3 起 consultation 有自己的写接口，因此这里比较“写入前后”的增量，而不是要求空表。
    """

    def count(domain: str) -> int:
        engine = sa.create_engine(platform.role_url(domain), poolclass=NullPool)
        try:
            with engine.connect() as connection:
                return int(
                    connection.execute(sa.text("SELECT count(*) FROM idempotency_records")).scalar()
                    or 0
                )
        finally:
            engine.dispose()

    consultation_before = count("consultation")
    identity_before = count("identity")

    engine = sa.create_engine(platform.role_url("identity"), poolclass=NullPool)
    try:
        with Session(engine) as session:
            store = IdempotencyStore(session, schema="identity", scope="integration:schema-isolation")
            store.record(
                user_id=999,
                key="it-schema-isolation-probe-0001",
                request_fingerprint=fingerprint({"probe": "schema-isolation"}),
                status_code=201,
                response_body={"ok": True},
            )
            session.commit()
    finally:
        engine.dispose()

    assert count("identity") == identity_before + 1
    assert count("consultation") == consultation_before
