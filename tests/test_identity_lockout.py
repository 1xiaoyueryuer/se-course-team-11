"""登录失败临时锁定的真实进程集成测试。"""

import time
import uuid

import httpx
from conftest import Platform


def login(platform: Platform, username: str, password: str) -> httpx.Response:
    return httpx.post(
        f"{platform.gateway_url}/api/v1/auth/login",
        json={"username": username, "password": password},
        timeout=15,
    )


def test_consecutive_login_failures_lock_temporarily_and_reset_on_success(
    platform: Platform,
) -> None:
    admin = login(platform, platform.seed_admin, platform.seed_admin_password)
    assert admin.status_code == 200
    admin_token = admin.json()["access_token"]
    username = f"it-lock-{uuid.uuid4().hex[:8]}"
    password = "lockout-pass-123"
    created = httpx.post(
        f"{platform.gateway_url}/api/v1/admin/users",
        headers={"Authorization": f"Bearer {admin_token}", "Content-Type": "application/json"},
        json={
            "username": username,
            "password": password,
            "display_name": "登录锁定测试",
            "role": "student",
            "student_no": f"ITLOCK{uuid.uuid4().hex[:8]}",
            "identity_category": "本科生",
            "reason": "集成测试预置登录锁定账号",
        },
        timeout=15,
    )
    assert created.status_code == 201, created.text

    for _ in range(4):
        failed = login(platform, username, "wrong-password-123")
        assert failed.status_code == 401, failed.text
        assert failed.json()["code"] == "INVALID_CREDENTIALS"

    fifth = login(platform, username, "wrong-password-123")
    assert fifth.status_code == 429, fifth.text
    assert fifth.json()["code"] == "RATE_LIMITED"
    assert int(fifth.headers["Retry-After"]) >= 1

    locked = login(platform, username, password)
    assert locked.status_code == 429
    assert locked.json()["code"] == "RATE_LIMITED"

    # conftest 将锁定时间缩短到 2 秒；到期后正确口令可登录并清除失败记录。
    time.sleep(2.2)
    recovered = login(platform, username, password)
    assert recovered.status_code == 200, recovered.text
