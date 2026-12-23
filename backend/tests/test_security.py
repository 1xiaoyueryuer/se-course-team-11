"""认证与角色依赖测试（不连数据库，只验证令牌与依赖语义）。"""

from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from se_course_common.errors import AppError
from se_course_common.security import (
    JWT_ALGORITHM,
    CurrentUser,
    bearer_token,
    create_access_token,
    decode_access_token,
    hash_password,
    require_roles,
    verify_password,
)
from se_course_common.web import create_service_app

SECRET = "unit-test-secret-with-at-least-32-characters"


def test_password_hash_roundtrip() -> None:
    digest = hash_password("Str0ng-Passw0rd!", rounds=4)
    assert digest != "Str0ng-Passw0rd!"
    assert verify_password("Str0ng-Passw0rd!", digest)
    assert not verify_password("wrong-password", digest)
    assert not verify_password("Str0ng-Passw0rd!", "not-a-bcrypt-hash")


def test_access_token_roundtrip_carries_role_and_version() -> None:
    token = create_access_token(
        user_id=7,
        role="staff",
        unit_id=3,
        token_version=4,
        secret=SECRET,
        ttl_minutes=30,
    )
    user = decode_access_token(token, secret=SECRET)
    assert user == CurrentUser(id=7, role="staff", unit_id=3, token_version=4)


def test_token_without_unit_is_allowed_for_admin() -> None:
    token = create_access_token(
        user_id=1, role="admin", unit_id=None, token_version=0, secret=SECRET, ttl_minutes=5
    )
    assert decode_access_token(token, secret=SECRET).unit_id is None


def test_expired_token_is_unauthenticated() -> None:
    expired = jwt.encode(
        {
            "sub": "1",
            "role": "student",
            "ver": 0,
            "unit_id": None,
            "exp": datetime.now(timezone.utc) - timedelta(minutes=1),
        },
        SECRET,
        algorithm=JWT_ALGORITHM,
    )
    with pytest.raises(AppError) as excinfo:
        decode_access_token(expired, secret=SECRET)
    assert excinfo.value.code.value == "UNAUTHENTICATED"


def test_token_signed_with_other_secret_is_rejected() -> None:
    token = create_access_token(
        user_id=2,
        role="student",
        unit_id=None,
        token_version=0,
        secret="another-secret-with-at-least-32-characters",
        ttl_minutes=5,
    )
    with pytest.raises(AppError):
        decode_access_token(token, secret=SECRET)


def test_unknown_role_is_rejected_when_signing() -> None:
    with pytest.raises(ValueError):
        create_access_token(
            user_id=2,
            role="unit_admin",
            unit_id=None,
            token_version=0,
            secret=SECRET,
            ttl_minutes=5,
        )


@pytest.mark.parametrize(
    "header",
    [None, "", "Basic abc", "Bearer", "bearer ", "Token abc"],
)
def test_bearer_token_rejects_malformed_headers(header: str | None) -> None:
    with pytest.raises(AppError):
        bearer_token(header)


def test_bearer_token_accepts_bearer_scheme_case_insensitively() -> None:
    assert bearer_token("BEARER abc.def") == "abc.def"


@pytest.fixture
def client() -> TestClient:
    app: FastAPI = create_service_app(
        service_name="security-test",
        title="角色依赖测试",
        cors_origins=["http://localhost:5173"],
    )
    student_only = require_roles("student", secret_getter=lambda: SECRET)
    any_role = require_roles(secret_getter=lambda: SECRET)

    @app.get("/api/v1/student-only")
    def student_view(user: CurrentUser = Depends(student_only)) -> dict:
        return {"user_id": user.id, "role": user.role}

    @app.get("/api/v1/any")
    def any_view(user: CurrentUser = Depends(any_role)) -> dict:
        return {"user_id": user.id}

    return TestClient(app)


def test_missing_token_is_401(client: TestClient) -> None:
    response = client.get("/api/v1/student-only")
    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHENTICATED"
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_wrong_role_is_403(client: TestClient) -> None:
    token = create_access_token(
        user_id=9, role="staff", unit_id=1, token_version=0, secret=SECRET, ttl_minutes=5
    )
    response = client.get(
        "/api/v1/student-only", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN_ROLE"


def test_matching_role_passes(client: TestClient) -> None:
    token = create_access_token(
        user_id=5, role="student", unit_id=None, token_version=2, secret=SECRET, ttl_minutes=5
    )
    response = client.get(
        "/api/v1/student-only", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 200
    assert response.json() == {"user_id": 5, "role": "student"}


def test_admin_passes_any_role_view(client: TestClient) -> None:
    token = create_access_token(
        user_id=1, role="admin", unit_id=None, token_version=0, secret=SECRET, ttl_minutes=5
    )
    response = client.get("/api/v1/any", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
