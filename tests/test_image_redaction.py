"""FR-21 图片打码：原图与公开遮挡副本分离、读取授权与版本更新。"""

import base64
import uuid

import httpx
import pytest

from conftest import Platform, ensure_topic_unit

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8AAAwAB/wGEhwcAAAAASUVORK5CYII="
)
MASKED_1 = PNG + b"masked-copy-v1"
MASKED_2 = PNG + b"masked-copy-v2"
STAFF_PASSWORD = "it-image-staff-password-123"


def login(platform: Platform, username: str, password: str | None = None) -> str:
    response = httpx.post(
        f"{platform.gateway_url}/api/v1/auth/login",
        json={"username": username, "password": password or platform.seed_demo_password},
        timeout=15,
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def get(platform: Platform, token: str, path: str) -> httpx.Response:
    return httpx.get(f"{platform.gateway_url}{path}", headers=auth(token), timeout=15)


def post(platform: Platform, token: str, path: str, payload: dict | None = None) -> httpx.Response:
    return httpx.post(
        f"{platform.gateway_url}{path}",
        headers=auth(token),
        json=payload if payload is not None else {},
        timeout=15,
    )


def get_bytes(platform: Platform, token: str, url: str) -> httpx.Response:
    return httpx.get(
        f"{platform.gateway_url}{url}",
        headers={"Authorization": f"Bearer {token}"},
        timeout=15,
    )


@pytest.fixture(scope="module")
def admin(platform: Platform) -> str:
    return login(platform, platform.seed_admin, platform.seed_admin_password)


@pytest.fixture(scope="module")
def student_owner(platform: Platform) -> str:
    return login(platform, "student01")


@pytest.fixture(scope="module")
def student_other(platform: Platform) -> str:
    return login(platform, "student02")


@pytest.fixture(scope="module")
def staff_context(platform: Platform, admin: str) -> tuple[str, dict]:
    units = get(platform, admin, "/api/v1/units?page_size=100").json()["items"]
    topics = get(platform, admin, "/api/v1/topics?page_size=100").json()["items"]
    unit = next(item for item in units if item["is_active"])
    topic = next(item for item in topics if item["is_active"])
    username = f"it-image-staff-{uuid.uuid4().hex[:8]}"
    created = post(
        platform,
        admin,
        "/api/v1/admin/users",
        {
            "username": username,
            "password": STAFF_PASSWORD,
            "display_name": "图片打码测试经办",
            "role": "staff",
            "unit_id": unit["id"],
            "identity_category": "工作人员",
            "reason": "图片打码集成测试预置经办人员",
        },
    )
    assert created.status_code == 201, created.text
    ensure_topic_unit(platform, admin, topic_id=topic["id"], unit_id=unit["id"])
    return login(platform, username, STAFF_PASSWORD), {
        "unit_id": unit["id"],
        "topic_id": topic["id"],
    }


def upload_image(platform: Platform, token: str) -> tuple[int, str]:
    response = httpx.post(
        f"{platform.gateway_url}/api/v1/images",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": ("photo.png", PNG, "image/png")},
        timeout=15,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    return body["image_id"], body["url"]


def redact(
    platform: Platform, admin: str, consultation_id: int, image_id: int, content: bytes, reason: str
) -> httpx.Response:
    return httpx.post(
        f"{platform.gateway_url}/api/v1/admin/consultations/{consultation_id}/images/{image_id}/redact",
        headers={
            "Authorization": f"Bearer {admin}",
            "Idempotency-Key": uuid.uuid4().hex,
        },
        data={"reason": reason},
        files={"file": ("masked.png", content, "image/png")},
        timeout=15,
    )


def test_image_redaction_separates_public_copy_and_original(
    platform: Platform,
    admin: str,
    student_owner: str,
    student_other: str,
    staff_context: tuple[str, dict],
) -> None:
    staff, context = staff_context
    image_id, original_url = upload_image(platform, student_owner)
    submitted = post(
        platform,
        student_owner,
        "/api/v1/consultations",
        {
            "type": "repair",
            "topic_id": context["topic_id"],
            "unit_id": context["unit_id"],
            "content": "宿舍墙面有裂缝，附上现场照片，希望安排维修。",
            "visibility": "public",
            "identity_visible_to_unit": False,
            "phone_included": False,
            "image_ids": [image_id],
            "confirm_visibility": True,
        },
    )
    assert submitted.status_code == 201, submitted.text
    consultation_id = submitted.json()["consultation_id"]
    assert post(platform, staff, f"/api/v1/consultations/{consultation_id}/claim").status_code == 200
    assert (
        post(
            platform,
            staff,
            f"/api/v1/consultations/{consultation_id}/final-reply",
            {"content": "已安排人员上门检查并修补墙面。"},
        ).status_code
        == 200
    )

    # 打码前：已办结公开咨询的原图对登录用户可见。
    before = get(platform, student_other, f"/api/v1/public/consultations/{consultation_id}")
    assert before.status_code == 200
    assert before.json()["images"][0]["url"] == original_url
    assert before.json()["images"][0]["redacted"] is False
    assert get_bytes(platform, student_other, original_url).status_code == 200

    # 管理员图片列表：仅管理员可访问，包含原图与未打码状态。
    assert get(platform, student_other, "/api/v1/admin/consultations/images").status_code == 403
    listed = get(platform, admin, "/api/v1/admin/consultations/images?page_size=100")
    assert listed.status_code == 200, listed.text
    group = next(
        item for item in listed.json()["items"] if item["consultation_id"] == consultation_id
    )
    assert group["images"][0]["image_id"] == image_id
    assert group["images"][0]["redacted"] is False
    assert group["images"][0]["public_url"] is None

    # 非管理员不能打码。
    forbidden = redact(platform, student_other, consultation_id, image_id, MASKED_1, "越权尝试打码")
    assert forbidden.status_code == 403

    # 管理员确认图片打码：生成公开遮挡副本，原图保持不变。
    first = redact(platform, admin, consultation_id, image_id, MASKED_1, "遮挡图片中的人脸信息")
    assert first.status_code == 200, first.text
    first_body = first.json()
    assert first_body["publication_action"] == "replaced"
    first_public_url = first_body["image"]["public_url"]
    assert first_public_url and first_public_url != original_url
    assert first_body["image"]["redacted"] is True
    assert first_body["image"]["redaction_reason"] == "遮挡图片中的人脸信息"

    # 公开详情与公开接口只返回公开遮挡副本。
    public_detail = get(
        platform, student_other, f"/api/v1/public/consultations/{consultation_id}"
    ).json()
    assert public_detail["redacted"] is True
    assert public_detail["images"][0]["url"] == first_public_url
    assert public_detail["images"][0]["redacted"] is True
    assert any(
        "公开图片进行遮挡处理" in event["text"] for event in public_detail["events"]
    )
    public_file = get_bytes(platform, student_other, first_public_url)
    assert public_file.status_code == 200
    assert public_file.content == MASKED_1

    # 原图只允许本人／目标单位经办人／管理员读取，其他学生不能通过旧 URL 读取。
    assert get_bytes(platform, student_other, original_url).status_code == 404
    assert get_bytes(platform, student_owner, original_url).content == PNG
    assert get_bytes(platform, staff, original_url).content == PNG
    assert get_bytes(platform, admin, original_url).content == PNG
    owner_detail = get(
        platform, student_owner, f"/api/v1/me/consultations/{consultation_id}"
    ).json()
    assert owner_detail["images"][0]["url"] == original_url
    assert owner_detail["images"][0]["public_url"] == first_public_url

    # 管理员再次打码会生成新的公开副本，旧公开副本地址立即失效。
    second = redact(platform, admin, consultation_id, image_id, MASKED_2, "进一步遮挡图片信息")
    assert second.status_code == 200, second.text
    second_public_url = second.json()["image"]["public_url"]
    assert second_public_url and second_public_url != first_public_url
    assert get_bytes(platform, student_other, first_public_url).status_code == 404
    assert get_bytes(platform, student_other, second_public_url).content == MASKED_2
    assert get_bytes(platform, student_owner, original_url).content == PNG
    latest = get(
        platform, student_other, f"/api/v1/public/consultations/{consultation_id}"
    ).json()
    assert latest["images"][0]["url"] == second_public_url
    # 内部事件记录了操作者、原因、前后版本。
    staff_detail = get(
        platform, staff, f"/api/v1/unit/consultations/{consultation_id}"
    ).json()
    events = [
        event
        for event in staff_detail["events"]
        if event["event_type"] == "image_redacted" and event["reason"] == "进一步遮挡图片信息"
    ]
    assert events
    assert events[-1]["payload"]["before_value"]["public_storage_key"]
    assert events[-1]["payload"]["after_value"]["public_storage_key"]
