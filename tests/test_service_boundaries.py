"""服务边界与数据库隔离的集成测试（真实 PostgreSQL＋七个真实进程）。

覆盖需求规格 QN-12／BR-01 的关键主张：跨服务数据访问不是靠代码约定，而是被数据库权限拒绝；
网关不代理``/internal/*``，上游不可用时不谎报健康也不返回空数据。
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
import sqlalchemy as sa
import yaml
from sqlalchemy.pool import NullPool

DOMAINS = ("identity", "directory", "consultation", "notification", "analytics", "ai")

# 只读投影服务没有幂等表，读取探测用建表探测代替。
TABLED_DOMAINS = tuple(domain for domain in DOMAINS if domain != "analytics")

PAIRS = tuple((owner, other) for owner in DOMAINS for other in DOMAINS if owner != other)

REPO_ROOT = Path(__file__).resolve().parents[1]


def _engine(url: str) -> sa.Engine:
    return sa.create_engine(url, poolclass=NullPool)


def test_compose_wires_consultation_upstream_urls() -> None:
    """容器内不能回落到 127.0.0.1 的默认上游地址，否则提交和办理都会 503。"""

    compose = yaml.safe_load(
        (REPO_ROOT / "deploy/compose/docker-compose.yml").read_text(encoding="utf-8")
    )
    environment = compose["services"]["consultation"]["environment"]
    assert environment["IDENTITY_BASE_URL"] == "http://identity:8001"
    assert environment["DIRECTORY_BASE_URL"] == "http://directory:8002"


@pytest.mark.parametrize("domain", DOMAINS)
def test_each_service_reports_healthy(platform, domain: str) -> None:
    response = httpx.get(f"{platform.url(domain)}/healthz", timeout=10)
    assert response.status_code == 200, platform.log_tail(domain)
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == domain
    assert body["checks"]["database"] == "ok"


def test_gateway_health_aggregates_all_upstreams(platform) -> None:
    response = httpx.get(f"{platform.gateway_url}/healthz", timeout=20)
    assert response.status_code == 200, platform.log_tail("gateway")
    body = response.json()
    assert body["service"] == "gateway"
    assert body["checks"]["upstreams"] == "ok"


def test_each_role_uses_its_own_schema_as_search_path(platform) -> None:
    for domain in DOMAINS:
        engine = _engine(platform.role_url(domain))
        try:
            with engine.connect() as connection:
                search_path = connection.execute(sa.text("SHOW search_path")).scalar()
                assert search_path == domain
        finally:
            engine.dispose()


@pytest.mark.parametrize("domain", DOMAINS)
def test_migration_version_table_lives_in_own_schema(platform, domain: str) -> None:
    engine = _engine(platform.role_url(domain))
    try:
        with engine.connect() as connection:
            version = connection.execute(sa.text("SELECT version_num FROM alembic_version")).scalar()
            assert version, f"{domain} 未完成迁移"
    finally:
        engine.dispose()


@pytest.mark.parametrize("domain", TABLED_DOMAINS)
def test_own_table_is_readable_by_owner(platform, domain: str) -> None:
    """正向对照：后面对其他 schema 断言的“拒绝”不是因为表不存在或查询写错。"""

    engine = _engine(platform.role_url(domain))
    try:
        with engine.connect() as connection:
            count = connection.execute(
                sa.text(f"SELECT count(*) FROM {domain}.idempotency_records")
            ).scalar()
            assert isinstance(count, int)
    finally:
        engine.dispose()


@pytest.mark.parametrize("owner,other", PAIRS)
def test_role_cannot_create_tables_in_another_schema(platform, owner: str, other: str) -> None:
    engine = _engine(platform.role_url(owner))
    try:
        with engine.connect() as connection:
            with pytest.raises(sa.exc.ProgrammingError) as excinfo:
                connection.execute(sa.text(f"CREATE TABLE {other}.probe_from_{owner} (id integer)"))
            assert "permission denied" in str(excinfo.value).lower()
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    "owner,other", tuple((o, t) for o, t in PAIRS if t in TABLED_DOMAINS)
)
def test_role_cannot_read_another_schema_table(platform, owner: str, other: str) -> None:
    engine = _engine(platform.role_url(owner))
    try:
        with engine.connect() as connection:
            with pytest.raises(sa.exc.ProgrammingError) as excinfo:
                connection.execute(
                    sa.text(f"SELECT count(*) FROM {other}.idempotency_records")
                )
            assert "permission denied" in str(excinfo.value).lower()
    finally:
        engine.dispose()


@pytest.mark.parametrize("domain", DOMAINS)
def test_role_can_create_and_drop_in_own_schema(platform, domain: str) -> None:
    engine = _engine(platform.role_url(domain))
    try:
        with engine.begin() as connection:
            connection.execute(sa.text(f"CREATE TABLE {domain}.probe_own_{domain} (id integer)"))
            connection.execute(sa.text(f"DROP TABLE {domain}.probe_own_{domain}"))
    finally:
        engine.dispose()


def test_gateway_does_not_proxy_internal_prefixes(platform) -> None:
    for path in ("/internal/users:batch", "/api/v1/internal/users", "/internal/units:batch"):
        response = httpx.get(f"{platform.gateway_url}{path}", timeout=10)
        assert response.status_code == 404, path
        assert response.json()["code"] == "NOT_FOUND"


def test_gateway_reports_unavailable_upstream_instead_of_empty_data(platform) -> None:
    # 可选上游异常不再让网关存活检查失败，但就绪检查会明确报出降级上游。
    health = httpx.get(f"{platform.dead_gateway_url}/healthz", timeout=20)
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert "degraded" in health.json()["checks"]["upstreams"]
    assert "ai" in health.json()["checks"]["upstreams"]
    ready = httpx.get(f"{platform.dead_gateway_url}/readyz", timeout=20)
    assert ready.status_code == 503
    assert ready.json()["code"] == "SERVICE_UNAVAILABLE"
    assert "ai" in ready.json()["message"]

    # 网关在转发前先做粗粒度鉴权：缺令牌返回 401，不会因为上游不可用而变成 503。
    anonymous = httpx.get(f"{platform.dead_gateway_url}/api/v1/ai/conversations", timeout=20)
    assert anonymous.status_code == 401
    assert anonymous.json()["code"] == "UNAUTHENTICATED"

    login = httpx.post(
        f"{platform.dead_gateway_url}/api/v1/auth/login",
        json={"username": "student01", "password": platform.seed_demo_password},
        timeout=20,
    )
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]

    proxied = httpx.get(
        f"{platform.dead_gateway_url}/api/v1/ai/conversations",
        headers={"Authorization": f"Bearer {token}"},
        timeout=20,
    )
    assert proxied.status_code == 503
    body = proxied.json()
    assert body["code"] == "SERVICE_UNAVAILABLE"
    assert body["request_id"]


def test_request_id_is_propagated_to_the_owning_service(platform) -> None:
    """网关把请求 ID 透传给上游，上游的错误信封里出现同一个值。"""

    sent = "it-propagated-request-id"
    response = httpx.get(
        f"{platform.gateway_url}/api/v1/auth/not-implemented-yet",
        headers={"X-Request-Id": sent},
        timeout=10,
    )
    assert response.status_code == 404
    assert response.headers["X-Request-Id"] == sent
    assert response.json()["request_id"] == sent


def test_each_service_only_serves_its_own_paths(platform) -> None:
    """M1 尚未实现业务接口：直连服务访问未注册路径得到统一信封 404。"""

    response = httpx.get(f"{platform.url('identity')}/api/v1/consultations", timeout=10)
    assert response.status_code == 404
    body = response.json()
    assert body["code"] == "NOT_FOUND"
    assert body["request_id"]
