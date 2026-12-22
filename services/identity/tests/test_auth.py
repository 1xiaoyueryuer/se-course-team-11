import jwt
import pytest
from sqlalchemy import func, select

from identity_service.config import get_settings
from identity_service.db import SessionLocal
from identity_service.models import User
from se_course_common.security import decode_access_token, verify_password


def register_payload(**overrides):
    payload = {
        "student_no": "20210001",
        "phone": "13800000000",
        "password": "Password123",
        "display_name": "张三",
    }
    payload.update(overrides)
    return payload


def register(client, **overrides):
    return client.post("/api/v1/auth/register", json=register_payload(**overrides))


def test_register_returns_session_and_stores_bcrypt_hash(client):
    response = register(client)
    assert response.status_code == 201
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == get_settings().jwt_ttl_minutes * 60
    assert body["user"] == {
        "id": body["user"]["id"],
        "username": "20210001",
        "role": "student",
        "display_name": "张三",
        "phone": "13800000000",
        "unit": None,
    }

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == "20210001"))
        assert user is not None
        assert user.role == "student"
        assert user.phone == "13800000000"
        assert user.unit_id is None
        assert user.password_hash != "Password123"
        assert user.password_hash.startswith("$2")
        assert verify_password("Password123", user.password_hash)
        assert not verify_password("WrongPassword1", user.password_hash)

    payload = decode_access_token(body["access_token"], secret=get_settings().jwt_secret)
    assert payload["sub"] == str(body["user"]["id"])
    assert payload["role"] == "student"
    assert payload["unit_id"] is None
    assert payload["exp"] - payload["iat"] == body["expires_in"]


def test_register_rejects_duplicate_username_and_phone(client):
    assert register(client).status_code == 201

    duplicate_username = register(client, phone="13800000001")
    assert duplicate_username.status_code == 409
    assert duplicate_username.json()["error"]["code"] == "USERNAME_TAKEN"

    duplicate_phone = register(client, student_no="20210002")
    assert duplicate_phone.status_code == 409
    assert duplicate_phone.json()["error"]["code"] == "PHONE_TAKEN"

    with SessionLocal() as db:
        assert db.scalar(select(func.count(User.id))) == 1


@pytest.mark.parametrize(
    "field, value",
    [
        ("password", "abcdefgh"),
        ("password", "12345678"),
        ("password", "short1"),
        ("student_no", "abc"),
        ("student_no", "20210001!"),
        ("phone", "12800000000"),
        ("phone", "1380000000"),
    ],
)
def test_register_wraps_validation_errors_with_field_details(client, field, value):
    response = register(client, **{field: value})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    assert error["message"]
    assert field in error["details"]


def test_register_ignores_extra_privilege_fields(client):
    response = client.post(
        "/api/v1/auth/register",
        json=register_payload(role="staff", unit_id=1, is_active=False),
    )
    assert response.status_code == 201
    user = response.json()["user"]
    assert user["role"] == "student"
    assert user["unit"] is None

    with SessionLocal() as db:
        stored = db.scalar(select(User).where(User.username == "20210001"))
        assert stored.role == "student"
        assert stored.unit_id is None
        assert stored.is_active is True


def test_login_for_student_and_staff(client, staff_factory):
    assert register(client).status_code == 201
    staff_factory(unit_code="hqglzx", password="StaffPass123")

    student_login = client.post(
        "/api/v1/auth/login", json={"username": "20210001", "password": "Password123"}
    )
    assert student_login.status_code == 200
    assert student_login.json()["user"]["role"] == "student"

    staff_login = client.post(
        "/api/v1/auth/login", json={"username": "hqglzx", "password": "StaffPass123"}
    )
    assert staff_login.status_code == 200
    staff = staff_login.json()["user"]
    assert staff["role"] == "staff"
    assert staff["unit"]["code"] == "hqglzx"
    assert staff["unit"]["name"] == "后勤管理服务中心"
    assert staff["phone"] is None


def test_login_does_not_distinguish_wrong_password_and_unknown_account(client, staff_factory):
    assert register(client).status_code == 201
    staff_factory()

    wrong_password = client.post(
        "/api/v1/auth/login", json={"username": "20210001", "password": "WrongPass123"}
    )
    unknown_account = client.post(
        "/api/v1/auth/login", json={"username": "20219999", "password": "WrongPass123"}
    )
    assert wrong_password.status_code == unknown_account.status_code == 401
    assert wrong_password.json()["error"]["code"] == "INVALID_CREDENTIALS"
    assert unknown_account.json()["error"]["code"] == "INVALID_CREDENTIALS"
    assert wrong_password.json()["error"]["message"] == unknown_account.json()["error"]["message"]


def test_disabled_account_cannot_login_or_use_existing_token(client):
    assert register(client).status_code == 201
    login = client.post(
        "/api/v1/auth/login", json={"username": "20210001", "password": "Password123"}
    )
    token = login.json()["access_token"]

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == "20210001"))
        user.is_active = False
        db.commit()

    disabled_login = client.post(
        "/api/v1/auth/login", json={"username": "20210001", "password": "Password123"}
    )
    assert disabled_login.status_code == 403
    assert disabled_login.json()["error"]["code"] == "ACCOUNT_DISABLED"

    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 403
    assert me.json()["error"]["code"] == "ACCOUNT_DISABLED"


def test_me_requires_valid_token(client):
    unauthenticated = client.get("/api/v1/auth/me")
    assert unauthenticated.status_code == 401
    assert unauthenticated.json()["error"]["code"] == "UNAUTHENTICATED"

    invalid = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not-a-jwt"})
    assert invalid.status_code == 401
    assert invalid.json()["error"]["code"] == "UNAUTHENTICATED"

    assert register(client).status_code == 201
    login = client.post(
        "/api/v1/auth/login", json={"username": "20210001", "password": "Password123"}
    )
    me = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {login.json()['access_token']}"},
    )
    assert me.status_code == 200
    assert me.json()["username"] == "20210001"
    assert me.json()["role"] == "student"


def test_expired_token_is_rejected(client):
    assert register(client).status_code == 201
    login = client.post(
        "/api/v1/auth/login", json={"username": "20210001", "password": "Password123"}
    )
    token = login.json()["access_token"]
    payload = jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"])
    payload["exp"] = payload["iat"] - 1
    expired = jwt.encode(payload, get_settings().jwt_secret, algorithm="HS256")

    response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired}"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"


def test_change_password_updates_bcrypt_hash(client):
    assert register(client).status_code == 201
    login = client.post(
        "/api/v1/auth/login", json={"username": "20210001", "password": "Password123"}
    )
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    wrong_current = client.post(
        "/api/v1/auth/password",
        headers=headers,
        json={"current_password": "NotThePassword1", "new_password": "NewPassword456"},
    )
    assert wrong_current.status_code == 422
    assert wrong_current.json()["error"]["code"] == "VALIDATION_FAILED"
    assert "current_password" in wrong_current.json()["error"]["details"]

    weak_new = client.post(
        "/api/v1/auth/password",
        headers=headers,
        json={"current_password": "Password123", "new_password": "onlyletters"},
    )
    assert weak_new.status_code == 422
    assert "new_password" in weak_new.json()["error"]["details"]

    changed = client.post(
        "/api/v1/auth/password",
        headers=headers,
        json={"current_password": "Password123", "new_password": "NewPassword456"},
    )
    assert changed.status_code == 200
    assert changed.json()["message"] == "密码已修改"

    old_login = client.post(
        "/api/v1/auth/login", json={"username": "20210001", "password": "Password123"}
    )
    assert old_login.status_code == 401
    new_login = client.post(
        "/api/v1/auth/login", json={"username": "20210001", "password": "NewPassword456"}
    )
    assert new_login.status_code == 200

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == "20210001"))
        assert verify_password("NewPassword456", user.password_hash)
        assert not verify_password("Password123", user.password_hash)
