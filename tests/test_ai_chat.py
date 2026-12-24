"""F06 简易智能问答：真实进程＋真实 PostgreSQL 的接口与边界测试。"""

import uuid

import httpx

from conftest import Platform

STAFF_PASSWORD = "it-ai-staff-password-123"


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


def post(platform: Platform, token: str | None, path: str, payload: dict) -> httpx.Response:
    headers = auth(token) if token else {"Content-Type": "application/json"}
    return httpx.post(
        f"{platform.gateway_url}{path}", headers=headers, json=payload, timeout=15
    )


def create_public_consultation(platform: Platform, admin: str) -> tuple[int, str]:
    units = httpx.get(
        f"{platform.gateway_url}/api/v1/units?page_size=100", headers=auth(admin), timeout=15
    ).json()["items"]
    topics = httpx.get(
        f"{platform.gateway_url}/api/v1/topics?page_size=100", headers=auth(admin), timeout=15
    ).json()["items"]
    unit = next(item for item in units if item["is_active"])
    topic = next(item for item in topics if item["is_active"])

    username = f"it-ai-staff-{uuid.uuid4().hex[:8]}"
    created = post(
        platform,
        admin,
        "/api/v1/admin/users",
        {
            "username": username,
            "password": STAFF_PASSWORD,
            "display_name": "智能问答测试经办",
            "role": "staff",
            "unit_id": unit["id"],
            "identity_category": "工作人员",
            "reason": "智能问答集成测试预置经办人员",
        },
    )
    assert created.status_code == 201, created.text
    staff = login(platform, username, STAFF_PASSWORD)
    student = login(platform, "student01")

    submitted = post(
        platform,
        student,
        "/api/v1/consultations",
        {
            "type": "repair",
            "topic_id": topic["id"],
            "unit_id": unit["id"],
            "content": "宿舍空调连续两天不制冷，希望尽快安排维修。",
            "visibility": "public",
            "identity_visible_to_unit": False,
            "phone_included": False,
            "image_ids": [],
            "confirm_visibility": True,
        },
    )
    assert submitted.status_code == 201, submitted.text
    consultation_id = submitted.json()["consultation_id"]
    claimed = post(platform, staff, f"/api/v1/consultations/{consultation_id}/claim", {})
    assert claimed.status_code == 200, claimed.text
    replied = post(
        platform,
        staff,
        f"/api/v1/consultations/{consultation_id}/final-reply",
        {"content": "后勤已安排维修并更换空调，宿舍空调恢复正常制冷。"},
    )
    assert replied.status_code == 200, replied.text
    return consultation_id, unit["name"]


def test_simple_chat_answers_from_public_consultation_with_citation(platform: Platform) -> None:
    admin = login(platform, platform.seed_admin, platform.seed_admin_password)
    consultation_id, unit_name = create_public_consultation(platform, admin)
    student = login(platform, "student01")

    response = post(
        platform, student, "/api/v1/ai/chat", {"question": "宿舍空调不制冷怎么报修"}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mode"] == "simple_retrieval"
    assert body["ai_generated"] is False
    assert body["citations"], body
    citation = body["citations"][0]
    assert citation["consultation_id"] == consultation_id
    assert citation["unit_name"] == unit_name
    assert "已安排维修" in citation["answer"]
    assert "已安排维修" in body["answer"]
    assert "未接入大模型" in body["notice"]

    anonymous = post(platform, None, "/api/v1/ai/chat", {"question": "宿舍空调不制冷"})
    assert anonymous.status_code == 401
    staff = login(platform, "staff01")
    forbidden = post(platform, staff, "/api/v1/ai/chat", {"question": "宿舍空调不制冷"})
    assert forbidden.status_code == 403
    assert forbidden.json()["code"] == "FORBIDDEN_ROLE"


def test_simple_chat_without_basis_does_not_fabricate(platform: Platform) -> None:
    student = login(platform, "student02")
    response = post(
        platform,
        student,
        "/api/v1/ai/chat",
        {"question": "完全不存在的火星事务该怎么处理"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mode"] == "no_basis"
    assert body["ai_generated"] is False
    assert body["citations"] == []
    assert "暂未" in body["answer"]
    assert "转人工" in body["answer"]

    too_long = post(
        platform, student, "/api/v1/ai/chat", {"question": "问" * 501}
    )
    assert too_long.status_code == 422
    assert "question" in too_long.json()["field_errors"]
