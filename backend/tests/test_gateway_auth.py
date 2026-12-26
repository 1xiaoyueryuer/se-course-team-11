"""网关粗粒度鉴权单元测试（不连数据库）。"""

import pytest

from gateway.auth import authorize_request, is_public_request, required_roles
from se_course_common.errors import AppError, ErrorCode
from se_course_common.security import create_access_token

SECRET = "gateway-unit-test-secret-at-least-32-chars"


def _token(role: str, *, secret: str = SECRET) -> str:
    return create_access_token(
        user_id=11,
        role=role,
        unit_id=3 if role == "staff" else None,
        token_version=1,
        secret=secret,
        ttl_minutes=5,
    )


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/api/v1/auth/login"),
        ("POST", "/api/v1/auth/refresh"),
        ("POST", "/api/v1/auth/logout"),
        ("POST", "/api/v1/auth/handoff/exchange"),
        ("GET", "/api/v1/auth/not-implemented-yet"),
        ("POST", "/api/v1/users/register"),
        ("GET", "/api/v1/profile"),
        ("GET", "/api/v1/public/consultations"),
        ("GET", "/api/v1/public/consultations/12"),
        ("GET", "/api/v1/faq"),
        ("OPTIONS", "/api/v1/consultations"),
    ],
)
def test_public_requests_skip_gateway_token_check(method: str, path: str) -> None:
    assert is_public_request(method, path) is True
    assert authorize_request(method=method, path=path, authorization=None, secret=SECRET) is None


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/api/v1/faq/nominations"),
        ("GET", "/api/v1/faq/nominations"),
        ("GET", "/api/v1/public/consultations-summary"),
        ("GET", "/api/v1/consultations"),
    ],
)
def test_protected_requests_require_token(method: str, path: str) -> None:
    assert is_public_request(method, path) is False
    with pytest.raises(AppError) as excinfo:
        authorize_request(method=method, path=path, authorization=None, secret=SECRET)
    assert excinfo.value.code is ErrorCode.UNAUTHENTICATED


def test_malformed_or_wrong_signature_token_is_rejected() -> None:
    for authorization in ("Token abc", "Bearer not-a-jwt", f"Bearer {_token('student', secret='other-secret-at-least-32-characters')}"):
        with pytest.raises(AppError) as excinfo:
            authorize_request(
                method="GET",
                path="/api/v1/me/consultations",
                authorization=authorization,
                secret=SECRET,
            )
        assert excinfo.value.code is ErrorCode.UNAUTHENTICATED


def test_role_prefixes_are_enforced_with_path_boundaries() -> None:
    student = _token("student")
    staff = _token("staff")
    admin = _token("admin")

    # 管理、单位与统计前缀按角色限制。
    for role_token, path in (
        (student, "/api/v1/admin/users"),
        (student, "/api/v1/admin/consultations"),
        (student, "/api/v1/unit/consultations"),
        (student, "/api/v1/analytics/report"),
        (staff, "/api/v1/admin/users"),
        (staff, "/api/v1/analytics/report"),
        (admin, "/api/v1/unit/consultations"),
    ):
        with pytest.raises(AppError) as excinfo:
            authorize_request(method="GET", path=path, authorization=f"Bearer {role_token}", secret=SECRET)
        assert excinfo.value.code is ErrorCode.FORBIDDEN_ROLE

    # 角色匹配时通过，且下游继续做对象级授权。
    assert authorize_request(
        method="GET",
        path="/api/v1/unit/consultations",
        authorization=f"Bearer {staff}",
        secret=SECRET,
    ).role == "staff"
    assert authorize_request(
        method="GET",
        path="/api/v1/analytics/report",
        authorization=f"Bearer {admin}",
        secret=SECRET,
    ).role == "admin"
    assert authorize_request(
        method="GET",
        path="/api/v1/admin/users",
        authorization=f"Bearer {admin}",
        secret=SECRET,
    ).role == "admin"

    # /units 与 /unit 不是同一前缀；普通登录业务接口不限制具体角色。
    assert required_roles("/api/v1/units") is None
    assert authorize_request(
        method="GET",
        path="/api/v1/units",
        authorization=f"Bearer {student}",
        secret=SECRET,
    ).role == "student"
    assert authorize_request(
        method="POST",
        path="/api/v1/consultations",
        authorization=f"Bearer {staff}",
        secret=SECRET,
    ).role == "staff"
