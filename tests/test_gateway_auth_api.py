"""网关粗粒度鉴权的真实进程集成测试。"""

import httpx
import pytest

from conftest import Platform


def login(platform: Platform, username: str, password: str) -> str:
    response = httpx.post(
        f"{platform.gateway_url}/api/v1/auth/login",
        json={"username": username, "password": password},
        timeout=15,
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


@pytest.fixture(scope="module")
def student(platform: Platform) -> str:
    return login(platform, "student01", platform.seed_demo_password)


@pytest.fixture(scope="module")
def staff(platform: Platform) -> str:
    return login(platform, "staff01", platform.seed_demo_password)


@pytest.fixture(scope="module")
def admin(platform: Platform) -> str:
    return login(platform, platform.seed_admin, platform.seed_admin_password)


def _get(platform: Platform, token: str | None, path: str) -> httpx.Response:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return httpx.get(f"{platform.gateway_url}{path}", headers=headers, timeout=20)


def test_gateway_rejects_missing_or_invalid_token(platform: Platform) -> None:
    anonymous = _get(platform, None, "/api/v1/me/consultations")
    assert anonymous.status_code == 401
    assert anonymous.json()["code"] == "UNAUTHENTICATED"
    assert anonymous.headers["WWW-Authenticate"] == "Bearer"
    assert anonymous.headers["X-Request-Id"] == anonymous.json()["request_id"]

    malformed = _get(platform, "not-a-jwt", "/api/v1/me/consultations")
    assert malformed.status_code == 401
    assert malformed.json()["code"] == "UNAUTHENTICATED"

    # 受保护写接口在参数校验与转发前就被网关拦截。
    rejected = httpx.post(
        f"{platform.gateway_url}/api/v1/consultations",
        headers={"Authorization": "Bearer not-a-jwt", "Content-Type": "application/json"},
        content=b"{}",
        timeout=15,
    )
    assert rejected.status_code == 401
    assert rejected.json()["code"] == "UNAUTHENTICATED"


def test_gateway_enforces_coarse_role_prefixes(platform: Platform, student: str, staff: str, admin: str) -> None:
    for token, path in (
        (student, "/api/v1/admin/users"),
        (student, "/api/v1/admin/consultations"),
        (student, "/api/v1/unit/consultations"),
        (student, "/api/v1/analytics/report?from=2026-01-01&to=2026-01-02"),
        (staff, "/api/v1/admin/users"),
        (staff, "/api/v1/analytics/report?from=2026-01-01&to=2026-01-02"),
        (admin, "/api/v1/unit/consultations"),
    ):
        response = _get(platform, token, path)
        assert response.status_code == 403, (path, response.text)
        assert response.json()["code"] == "FORBIDDEN_ROLE"

    # 角色匹配后请求继续到达对应服务并由服务完成对象级授权。
    assert _get(platform, staff, "/api/v1/unit/consultations").status_code == 200
    report = _get(platform, admin, "/api/v1/analytics/report?from=2026-01-01&to=2026-01-02")
    assert report.status_code == 200, report.text
    assert _get(platform, admin, "/api/v1/admin/users?page_size=1").status_code == 200
    assert _get(platform, student, "/api/v1/me/consultations?page_size=1").status_code == 200


def test_gateway_leaves_auth_namespace_and_public_reads_open(platform: Platform) -> None:
    # 身份认证端点由 identity 自己区分公开／受保护，错误口令仍返回其业务错误码。
    wrong = httpx.post(
        f"{platform.gateway_url}/api/v1/auth/login",
        json={"username": "student01", "password": "wrong-password"},
        timeout=15,
    )
    assert wrong.status_code == 401
    assert wrong.json()["code"] == "INVALID_CREDENTIALS"

    # 公开只读资源不要求登录；常见问题申请不在放行范围。
    assert _get(platform, None, "/api/v1/public/consultations?page_size=1").status_code == 200
    assert _get(platform, None, "/api/v1/faq?page_size=1").status_code == 200
    assert httpx.post(
        f"{platform.gateway_url}/api/v1/faq/nominations",
        json={"consultation_id": 1, "reason": "网关鉴权测试"},
        timeout=15,
    ).status_code == 401


def test_trace_context_and_prometheus_metrics_are_exposed(platform: Platform, student: str) -> None:
    trace_id = "4bf92f3577b34da6a3ce929d0e0e4736"
    response = httpx.get(
        f"{platform.gateway_url}/api/v1/me/consultations?page_size=1",
        headers={
            "Authorization": f"Bearer {student}",
            "traceparent": f"00-{trace_id}-00ac3b8c4f5c7d9a-01",
            "X-Request-Id": "it-trace-request",
        },
        timeout=20,
    )
    assert response.status_code == 200, response.text
    assert response.headers["X-Trace-Id"] == trace_id
    assert response.headers["X-Request-Id"] == "it-trace-request"

    gateway_metrics = httpx.get(f"{platform.gateway_url}/metrics", timeout=10)
    assert gateway_metrics.status_code == 200
    assert 'se_course_http_requests_total{service="gateway"' in gateway_metrics.text
    identity_metrics = httpx.get(f"{platform.url('identity')}/metrics", timeout=10)
    assert identity_metrics.status_code == 200
    assert 'se_course_http_requests_total{service="identity"' in identity_metrics.text
