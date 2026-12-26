"""F01 身份与权限：真实进程＋真实 PostgreSQL 的接口与权限边界测试。

覆盖需求 FR-01／FR-02／FR-16／FR-22、BR-02／BR-26、QN-01／QN-02／QN-11 与场景 SC-01、
用例 UC-01／UC-09。全部请求走网关（浏览器的真实路径），内部投影走服务直连。
"""

import uuid

import httpx
import pytest

from conftest import Platform

JSON = {"Content-Type": "application/json"}


def unique(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex[:8]}"


def login(platform: Platform, username: str, password: str) -> httpx.Response:
    return httpx.post(
        f"{platform.gateway_url}/api/v1/auth/login",
        json={"username": username, "password": password},
        timeout=15,
    )


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", **JSON}


def admin_token(platform: Platform) -> str:
    response = login(platform, platform.seed_admin, platform.seed_admin_password)
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def create_account(
    platform: Platform, token: str, *, role: str, **overrides
) -> httpx.Response:
    payload = {
        "username": unique(f"it-{role}-"),
        "password": "create-password-123",
        "display_name": f"测试{role}",
        "role": role,
        "reason": "集成测试预置账号",
        **overrides,
    }
    return httpx.post(
        f"{platform.gateway_url}/api/v1/admin/users",
        headers=auth(token),
        json=payload,
        timeout=15,
    )


def test_login_returns_token_and_self_profile(platform: Platform) -> None:
    response = login(platform, "student01", platform.seed_demo_password)
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {
        "access_token",
        "token_type",
        "expires_in",
        "refresh_token",
        "refresh_expires_in",
        "user",
    }
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 1800  # 短时访问令牌，默认 30 分钟
    assert body["user"]["role"] == "student"
    assert body["user"]["user_id"] > 0
    # 响应里不得出现口令摘要或任何 hash 字段名。
    assert "password" not in response.text
    assert "hash" not in response.text


@pytest.mark.parametrize(
    ("username", "role"),
    [("student01", "student"), ("staff01", "staff"), ("admin", "admin")],
)
def test_unified_login_handoff_routes_by_server_role_and_is_single_use(
    platform: Platform, username: str, role: str
) -> None:
    password = platform.seed_admin_password if role == "admin" else platform.seed_demo_password
    session = login(platform, username, password).json()
    assert session["user"]["role"] == role

    created = httpx.post(
        f"{platform.gateway_url}/api/v1/auth/handoff",
        headers=auth(session["access_token"]),
        json={"target_role": role},
        timeout=15,
    )
    assert created.status_code == 200, created.text
    handoff = created.json()
    assert handoff["expires_in"] == 60
    assert "access_token" not in created.text
    assert "refresh_token" not in created.text

    exchanged = httpx.post(
        f"{platform.gateway_url}/api/v1/auth/handoff/exchange",
        json={"code": handoff["code"], "target_role": role},
        timeout=15,
    )
    assert exchanged.status_code == 200, exchanged.text
    assert exchanged.json()["user"]["role"] == role

    replay = httpx.post(
        f"{platform.gateway_url}/api/v1/auth/handoff/exchange",
        json={"code": handoff["code"], "target_role": role},
        timeout=15,
    )
    assert replay.status_code == 401
    assert replay.json()["code"] == "UNAUTHENTICATED"


def test_handoff_rejects_role_mismatch_without_consuming_code(platform: Platform) -> None:
    session = login(platform, "student01", platform.seed_demo_password).json()
    wrong_target = httpx.post(
        f"{platform.gateway_url}/api/v1/auth/handoff",
        headers=auth(session["access_token"]),
        json={"target_role": "admin"},
        timeout=15,
    )
    assert wrong_target.status_code == 403
    assert wrong_target.json()["code"] == "FORBIDDEN_ROLE"

    created = httpx.post(
        f"{platform.gateway_url}/api/v1/auth/handoff",
        headers=auth(session["access_token"]),
        json={"target_role": "student"},
        timeout=15,
    )
    assert created.status_code == 200
    code = created.json()["code"]

    wrong_exchange = httpx.post(
        f"{platform.gateway_url}/api/v1/auth/handoff/exchange",
        json={"code": code, "target_role": "admin"},
        timeout=15,
    )
    assert wrong_exchange.status_code == 403
    assert wrong_exchange.json()["code"] == "FORBIDDEN_ROLE"

    correct_exchange = httpx.post(
        f"{platform.gateway_url}/api/v1/auth/handoff/exchange",
        json={"code": code, "target_role": "student"},
        timeout=15,
    )
    assert correct_exchange.status_code == 200, correct_exchange.text


def test_unknown_user_and_wrong_password_are_indistinguishable(platform: Platform) -> None:
    wrong = login(platform, "student01", "definitely-wrong")
    unknown = login(platform, "no-such-account", "definitely-wrong")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["code"] == unknown.json()["code"] == "INVALID_CREDENTIALS"
    assert wrong.json()["message"] == unknown.json()["message"]
    assert wrong.json()["request_id"]


def test_me_requires_token_and_returns_no_password(platform: Platform) -> None:
    anonymous = httpx.get(f"{platform.gateway_url}/api/v1/auth/me", timeout=15)
    assert anonymous.status_code == 401
    assert anonymous.json()["code"] == "UNAUTHENTICATED"
    assert set(anonymous.json()) == {"code", "message", "request_id"}

    token = login(platform, "student02", platform.seed_demo_password).json()["access_token"]
    me = httpx.get(f"{platform.gateway_url}/api/v1/auth/me", headers=auth(token), timeout=15)
    assert me.status_code == 200
    body = me.json()
    assert body["username"] == "student02"
    assert body["has_phone"] is True
    assert "password" not in me.text


def test_student_updates_own_phone_from_profile_identity_category_readonly(
    platform: Platform,
) -> None:
    admin = admin_token(platform)
    created = create_account(
        platform,
        admin,
        role="student",
        identity_category="本科生",
        student_no=unique("SN"),
        phone="13900001111",
    )
    assert created.status_code == 201, created.text
    user_id = created.json()["user_id"]
    username = created.json()["username"]
    token = login(platform, username, "create-password-123").json()["access_token"]

    updated = httpx.patch(
        f"{platform.gateway_url}/api/v1/auth/me",
        headers=auth(token),
        json={"phone": "13912345678"},
        timeout=15,
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["phone"] == "13912345678"
    assert body["has_phone"] is True
    assert body["identity_category"] == "本科生"
    me = httpx.get(f"{platform.gateway_url}/api/v1/auth/me", headers=auth(token), timeout=15)
    assert me.json()["phone"] == "13912345678"
    assert me.json()["identity_category"] == "本科生"

    cleared = httpx.patch(
        f"{platform.gateway_url}/api/v1/auth/me",
        headers=auth(token),
        json={"phone": None},
        timeout=15,
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["phone"] is None
    assert cleared.json()["has_phone"] is False

    for invalid in ("123", "abc", "", "123456789012345678901"):
        bad = httpx.patch(
            f"{platform.gateway_url}/api/v1/auth/me",
            headers=auth(token),
            json={"phone": invalid},
            timeout=15,
        )
        assert bad.status_code == 422, bad.text
        assert "phone" in bad.json()["field_errors"]

    readonly = httpx.patch(
        f"{platform.gateway_url}/api/v1/auth/me",
        headers=auth(token),
        json={"identity_category": "硕士研究生"},
        timeout=15,
    )
    assert readonly.status_code == 422, readonly.text
    assert "identity_category" in readonly.json()["field_errors"]
    still = httpx.get(f"{platform.gateway_url}/api/v1/auth/me", headers=auth(token), timeout=15)
    assert still.json()["identity_category"] == "本科生"

    extra = httpx.patch(
        f"{platform.gateway_url}/api/v1/auth/me",
        headers=auth(token),
        json={"phone": "13912345678", "role": "admin"},
        timeout=15,
    )
    assert extra.status_code == 422

    staff_token = login(platform, "staff01", platform.seed_demo_password).json()["access_token"]
    forbidden = httpx.patch(
        f"{platform.gateway_url}/api/v1/auth/me",
        headers=auth(staff_token),
        json={"phone": "13912345678"},
        timeout=15,
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["code"] == "FORBIDDEN_ROLE"

    audits = httpx.get(
        f"{platform.gateway_url}/api/v1/admin/users/{user_id}/audits",
        headers=auth(admin),
        timeout=15,
    )
    assert audits.status_code == 200, audits.text
    profile_audits = [
        item for item in audits.json()["items"] if item["action"] == "update_profile"
    ]
    assert {item["reason"] for item in profile_audits} >= {"本人修改手机号", "本人清除手机号"}
    assert any(
        item["after_value"]["phone_masked"] == "139****5678" for item in profile_audits
    )
    assert "13912345678" not in audits.text


@pytest.mark.parametrize("username", ["student01", "staff01"])
def test_non_admin_roles_are_rejected_on_admin_endpoints(
    platform: Platform, username: str
) -> None:
    password = (
        platform.seed_demo_password if username.startswith(("student", "staff")) else ""
    )
    token = login(platform, username, password).json()["access_token"]
    response = httpx.get(
        f"{platform.gateway_url}/api/v1/admin/users", headers=auth(token), timeout=15
    )
    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN_ROLE"


def test_admin_list_masks_phone_and_paginates(platform: Platform) -> None:
    token = admin_token(platform)
    response = httpx.get(
        f"{platform.gateway_url}/api/v1/admin/users?page=1&page_size=5",
        headers=auth(token),
        timeout=15,
    )
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"items", "page", "page_size", "total"}
    assert body["page"] == 1 and body["page_size"] == 5
    assert body["total"] >= 8
    assert len(body["items"]) == 5
    for item in body["items"]:
        assert "phone" not in item, "列表不得返回完整电话"
        assert item["phone_masked"] is None or "****" in item["phone_masked"]
    assert [item["user_id"] for item in body["items"]] == sorted(
        item["user_id"] for item in body["items"]
    )


def test_page_size_above_limit_is_field_error(platform: Platform) -> None:
    token = admin_token(platform)
    response = httpx.get(
        f"{platform.gateway_url}/api/v1/admin/users?page_size=101",
        headers=auth(token),
        timeout=15,
    )
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "VALIDATION_FAILED"
    assert "page_size" in body["field_errors"]


def test_admin_creates_account_with_audit(platform: Platform) -> None:
    token = admin_token(platform)
    student_no = f"IT{uuid.uuid4().hex[:6].upper()}"
    response = create_account(
        platform,
        token,
        role="student",
        student_no=student_no,
        phone="13900009999",
        identity_category="本科生",
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["role"] == "student"
    assert body["is_active"] is True
    assert body["phone"] == "13900009999"  # 管理员详情按权限矩阵可见完整电话

    audits = httpx.get(
        f"{platform.gateway_url}/api/v1/admin/users/{body['user_id']}/audits",
        headers=auth(token),
        timeout=15,
    )
    assert audits.status_code == 200
    items = audits.json()["items"]
    assert items[0]["action"] == "create_user"
    assert items[0]["reason"] == "集成测试预置账号"
    assert items[0]["before_value"] is None
    assert items[0]["after_value"]["phone_masked"] == "139****9999"
    assert "password" not in audits.text


def test_create_requires_reason_and_valid_role(platform: Platform) -> None:
    token = admin_token(platform)
    short_reason = create_account(platform, token, role="staff", reason="短")
    assert short_reason.status_code == 422
    assert "reason" in short_reason.json()["field_errors"]

    # 不设单位管理员角色：越权角色值必须被拒绝，且不会落库。
    bad_role = create_account(platform, token, role="unit_admin")
    assert bad_role.status_code == 422
    assert "role" in bad_role.json()["field_errors"]


def test_duplicate_username_and_student_no_conflict(platform: Platform) -> None:
    token = admin_token(platform)
    name = unique("it-dup-")
    first = create_account(platform, token, role="student", username=name)
    assert first.status_code == 201
    second = create_account(platform, token, role="student", username=name)
    assert second.status_code == 409
    assert second.json()["field_errors"]["username"]

    student_no = f"IT{uuid.uuid4().hex[:6].upper()}"
    a = create_account(platform, token, role="student", student_no=student_no)
    b = create_account(platform, token, role="student", student_no=student_no)
    assert a.status_code == 201 and b.status_code == 409
    assert b.json()["field_errors"]["student_no"]


def test_create_is_idempotent_with_same_key(platform: Platform) -> None:
    token = admin_token(platform)
    key = uuid.uuid4().hex
    name = unique("it-idem-")
    payload = {
        "username": name,
        "password": "create-password-123",
        "display_name": "幂等测试",
        "role": "student",
        "reason": "集成测试幂等",
    }
    first = httpx.post(
        f"{platform.gateway_url}/api/v1/admin/users",
        headers={**auth(token), "Idempotency-Key": key},
        json=payload,
        timeout=15,
    )
    second = httpx.post(
        f"{platform.gateway_url}/api/v1/admin/users",
        headers={**auth(token), "Idempotency-Key": key},
        json=payload,
        timeout=15,
    )
    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["user_id"] == second.json()["user_id"]

    conflict = httpx.post(
        f"{platform.gateway_url}/api/v1/admin/users",
        headers={**auth(token), "Idempotency-Key": key},
        json={**payload, "display_name": "换了内容"},
        timeout=15,
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "IDEMPOTENCY_CONFLICT"


def test_invalid_idempotency_key_is_rejected(platform: Platform) -> None:
    token = admin_token(platform)
    response = httpx.post(
        f"{platform.gateway_url}/api/v1/admin/users",
        headers={**auth(token), "Idempotency-Key": "short"},
        json={
            "username": unique("it-key-"),
            "password": "create-password-123",
            "display_name": "键格式",
            "role": "student",
            "reason": "集成测试键格式",
        },
        timeout=15,
    )
    assert response.status_code == 400
    assert response.json()["code"] == "IDEMPOTENCY_KEY_INVALID"
    assert "Idempotency-Key" in response.json()["field_errors"]


def test_disable_immediately_invalidates_access_and_refresh(platform: Platform) -> None:
    token = admin_token(platform)
    created = create_account(platform, token, role="student", password="disable-me-123")
    assert created.status_code == 201, created.text
    user_id = created.json()["user_id"]
    username = created.json()["username"]

    session = login(platform, username, "disable-me-123")
    assert session.status_code == 200
    access = session.json()["access_token"]
    refresh = session.json()["refresh_token"]

    disabled = httpx.post(
        f"{platform.gateway_url}/api/v1/admin/users/{user_id}/disable",
        headers=auth(token),
        json={"reason": "集成测试停用"},
        timeout=15,
    )
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["is_active"] is False
    assert disabled.json()["token_version"] == 2

    # 旧访问令牌在 identity 自身的接口上立即失效（其他服务为短 TTL 内失效）。
    stale = httpx.get(
        f"{platform.gateway_url}/api/v1/auth/me", headers=auth(access), timeout=15
    )
    assert stale.status_code in (401, 403), stale.text
    assert stale.json()["code"] in {"UNAUTHENTICATED", "ACCOUNT_DISABLED"}

    login_again = login(platform, username, "disable-me-123")
    assert login_again.status_code == 403
    assert login_again.json()["code"] == "ACCOUNT_DISABLED"

    rotated = httpx.post(
        f"{platform.gateway_url}/api/v1/auth/refresh",
        json={"refresh_token": refresh},
        timeout=15,
    )
    assert rotated.status_code == 401

    enabled = httpx.post(
        f"{platform.gateway_url}/api/v1/admin/users/{user_id}/enable",
        headers=auth(token),
        json={"reason": "集成测试恢复"},
        timeout=15,
    )
    assert enabled.status_code == 200
    # 停用期间签发的旧令牌不会因为重新启用而复活。
    assert httpx.get(
        f"{platform.gateway_url}/api/v1/auth/me", headers=auth(access), timeout=15
    ).status_code == 401


def test_admin_cannot_disable_self(platform: Platform) -> None:
    token = admin_token(platform)
    me = httpx.get(
        f"{platform.gateway_url}/api/v1/auth/me", headers=auth(token), timeout=15
    ).json()
    response = httpx.post(
        f"{platform.gateway_url}/api/v1/admin/users/{me['user_id']}/disable",
        headers=auth(token),
        json={"reason": "集成测试自停用"},
        timeout=15,
    )
    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"


def test_disable_twice_is_conflict(platform: Platform) -> None:
    token = admin_token(platform)
    created = create_account(platform, token, role="staff")
    user_id = created.json()["user_id"]
    first = httpx.post(
        f"{platform.gateway_url}/api/v1/admin/users/{user_id}/disable",
        headers=auth(token),
        json={"reason": "集成测试停用一次"},
        timeout=15,
    )
    second = httpx.post(
        f"{platform.gateway_url}/api/v1/admin/users/{user_id}/disable",
        headers=auth(token),
        json={"reason": "集成测试停用二次"},
        timeout=15,
    )
    assert first.status_code == 200 and second.status_code == 409
    assert second.json()["code"] == "CONFLICT"


def test_reset_password_rotates_credentials(platform: Platform) -> None:
    token = admin_token(platform)
    created = create_account(platform, token, role="staff", password="before-reset-123")
    user_id = created.json()["user_id"]
    username = created.json()["username"]
    old_session = login(platform, username, "before-reset-123")
    assert old_session.status_code == 200
    old_access = old_session.json()["access_token"]

    response = httpx.post(
        f"{platform.gateway_url}/api/v1/admin/users/{user_id}/reset-password",
        headers=auth(token),
        json={"password": "after-reset-456", "reason": "集成测试重置口令"},
        timeout=15,
    )
    assert response.status_code == 200, response.text
    assert login(platform, username, "before-reset-123").status_code == 401
    assert login(platform, username, "after-reset-456").status_code == 200
    assert httpx.get(
        f"{platform.gateway_url}/api/v1/auth/me", headers=auth(old_access), timeout=15
    ).status_code == 401


def test_logout_revokes_refresh_token(platform: Platform) -> None:
    session = login(platform, "student03", platform.seed_demo_password).json()
    logout = httpx.post(
        f"{platform.gateway_url}/api/v1/auth/logout",
        json={"refresh_token": session["refresh_token"]},
        timeout=15,
    )
    assert logout.status_code == 204
    reused = httpx.post(
        f"{platform.gateway_url}/api/v1/auth/refresh",
        json={"refresh_token": session["refresh_token"]},
        timeout=15,
    )
    assert reused.status_code == 401


def test_refresh_rotates_and_reuse_is_rejected(platform: Platform) -> None:
    session = login(platform, "student04", platform.seed_demo_password).json()
    first = httpx.post(
        f"{platform.gateway_url}/api/v1/auth/refresh",
        json={"refresh_token": session["refresh_token"]},
        timeout=15,
    )
    assert first.status_code == 200
    new_refresh = first.json()["refresh_token"]
    assert new_refresh != session["refresh_token"]

    replay = httpx.post(
        f"{platform.gateway_url}/api/v1/auth/refresh",
        json={"refresh_token": session["refresh_token"]},
        timeout=15,
    )
    assert replay.status_code == 401
    # 检测到旧令牌被复用后整族作废：新令牌也立即失效。
    assert httpx.post(
        f"{platform.gateway_url}/api/v1/auth/refresh",
        json={"refresh_token": new_refresh},
        timeout=15,
    ).status_code == 401


def test_update_requires_reason_and_audits_safe_fields(platform: Platform) -> None:
    token = admin_token(platform)
    created = create_account(platform, token, role="student", phone="13900008888")
    user_id = created.json()["user_id"]

    no_reason = httpx.patch(
        f"{platform.gateway_url}/api/v1/admin/users/{user_id}",
        headers=auth(token),
        json={"display_name": "缺原因"},
        timeout=15,
    )
    assert no_reason.status_code == 422
    assert "reason" in no_reason.json()["field_errors"]

    updated = httpx.patch(
        f"{platform.gateway_url}/api/v1/admin/users/{user_id}",
        headers=auth(token),
        json={"display_name": "改名后", "phone": "13900007777", "reason": "集成测试改资料"},
        timeout=15,
    )
    assert updated.status_code == 200, updated.text
    audits = httpx.get(
        f"{platform.gateway_url}/api/v1/admin/users/{user_id}/audits",
        headers=auth(token),
        timeout=15,
    ).json()["items"]
    update_audit = next(item for item in audits if item["action"] == "update_user")
    assert update_audit["before_value"]["phone_masked"] == "139****8888"
    assert update_audit["after_value"]["phone_masked"] == "139****7777"
    # 审计里出现遮挡值，但完整号码不落审计。
    assert "13900007777" not in str(update_audit)
    assert "13900008888" not in str(update_audit)


def test_filters_by_role_active_and_keyword(platform: Platform) -> None:
    token = admin_token(platform)
    response = httpx.get(
        f"{platform.gateway_url}/api/v1/admin/users?role=staff&q=staff01",
        headers=auth(token),
        timeout=15,
    )
    assert response.status_code == 200
    items = response.json()["items"]
    assert all(item["role"] == "staff" for item in items)
    assert any(item["username"] == "staff01" for item in items)
    assert 0 < response.json()["total"] <= 3


def test_internal_projection_needs_token_and_hides_phone(platform: Platform) -> None:
    direct = f"{platform.url('identity')}/internal/users/2/projection"
    anonymous = httpx.get(direct, timeout=15)
    assert anonymous.status_code == 401
    assert anonymous.json()["code"] == "INTERNAL_UNAUTHORIZED"

    with_token = httpx.get(
        direct, headers={"X-Internal-Token": "integration-test-internal-token"}, timeout=15
    )
    assert with_token.status_code == 200
    body = with_token.json()
    assert body["role"] == "student"
    assert "phone" not in body and body["has_phone"] is True
    assert "password" not in with_token.text

    via_gateway = httpx.get(
        f"{platform.gateway_url}/internal/users/2/projection", timeout=15
    )
    assert via_gateway.status_code == 404

    headers = {"X-Internal-Token": "integration-test-internal-token"}
    batch = httpx.get(
        f"{platform.url('identity')}/internal/users/projections",
        params={"ids": "2,2,999999"},
        headers=headers,
        timeout=15,
    )
    assert batch.status_code == 200, batch.text
    batch_body = batch.json()
    assert batch_body["count"] == 1
    assert batch_body["items"][0]["user_id"] == 2
    assert batch_body["items"][0]["display_name"]
    assert all("phone" not in item for item in batch_body["items"])
    assert "password" not in batch.text
    assert httpx.get(
        f"{platform.url('identity')}/internal/users/projections",
        params={"ids": "2"},
        timeout=15,
    ).status_code == 401
    assert httpx.get(
        f"{platform.url('identity')}/internal/users/projections",
        params={"ids": "bad"},
        headers=headers,
        timeout=15,
    ).status_code == 422


def test_no_self_registration_endpoint(platform: Platform) -> None:
    for path in ("/api/v1/auth/register", "/api/v1/auth/signup", "/api/v1/users/register"):
        response = httpx.post(
            f"{platform.gateway_url}{path}", json={"username": "self", "password": "x"}, timeout=15
        )
        assert response.status_code == 404
        assert response.json()["code"] == "NOT_FOUND"


def test_set_active_without_reason_is_field_error(platform: Platform) -> None:
    token = admin_token(platform)
    created = create_account(platform, token, role="staff")
    user_id = created.json()["user_id"]
    response = httpx.post(
        f"{platform.gateway_url}/api/v1/admin/users/{user_id}/disable",
        headers=auth(token),
        json={"reason": ""},
        timeout=15,
    )
    assert response.status_code == 422
    assert "reason" in response.json()["field_errors"]


def test_unknown_user_id_is_not_found(platform: Platform) -> None:
    token = admin_token(platform)
    response = httpx.get(
        f"{platform.gateway_url}/api/v1/admin/users/999999", headers=auth(token), timeout=15
    )
    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND"
