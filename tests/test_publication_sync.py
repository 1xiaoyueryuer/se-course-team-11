"""公开版本变更 → AI 索引同步、整改公开可见性与隐私通知的集成测试。

覆盖 FR-07/FR-18/FR-21、BR-22/BR-25、ST-10/ST-12、QN-04 的端到端闭环：
真实 PostgreSQL＋七个真实 uvicorn 进程（经网关），以及 notification worker 的真实内部调用。
"""

from __future__ import annotations

import uuid

import httpx
import pytest
import sqlalchemy as sa

from conftest import INTERNAL_TOKEN, Platform, ensure_topic_unit

INTERNAL = {"X-Internal-Token": INTERNAL_TOKEN}
ACCOUNT_PASSWORD = "it-account-pass-123456"
PHONE = "13912345678"


def login(platform: Platform, username: str, password: str | None = None) -> str:
    response = httpx.post(
        f"{platform.gateway_url}/api/v1/auth/login",
        json={"username": username, "password": password or platform.seed_demo_password},
        timeout=20,
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def get(platform: Platform, token: str, path: str, **kwargs) -> httpx.Response:
    return httpx.get(f"{platform.gateway_url}{path}", headers=auth(token), timeout=30, **kwargs)


def post(platform: Platform, token: str, path: str, payload: dict | None = None) -> httpx.Response:
    return httpx.post(
        f"{platform.gateway_url}{path}",
        headers=auth(token),
        json=payload if payload is not None else {},
        timeout=30,
    )


def patch(platform: Platform, token: str, path: str, payload: dict) -> httpx.Response:
    return httpx.patch(
        f"{platform.gateway_url}{path}", headers=auth(token), json=payload, timeout=30
    )


@pytest.fixture(scope="module")
def admin(platform: Platform) -> str:
    return login(platform, platform.seed_admin, platform.seed_admin_password)


@pytest.fixture(scope="module")
def context(platform: Platform, admin: str) -> dict[str, int]:
    units = get(platform, admin, "/api/v1/units?page_size=100").json()["items"]
    topics = get(platform, admin, "/api/v1/topics?page_size=100").json()["items"]
    unit_id = next(item["id"] for item in units if item["is_active"])
    topic_id = next(item["id"] for item in topics if item["is_active"])
    ensure_topic_unit(platform, admin, topic_id=topic_id, unit_id=unit_id)
    return {"unit_id": unit_id, "topic_id": topic_id}


@pytest.fixture(scope="module")
def staff(platform: Platform, admin: str, context: dict[str, int]) -> str:
    username = f"it-sync-staff-{uuid.uuid4().hex[:8]}"
    created = post(
        platform,
        admin,
        "/api/v1/admin/users",
        {
            "username": username,
            "password": ACCOUNT_PASSWORD,
            "display_name": "同步测试经办",
            "role": "staff",
            "unit_id": context["unit_id"],
            "identity_category": "工作人员",
            "reason": "公开版本同步集成测试",
        },
    )
    assert created.status_code == 201, created.text
    return login(platform, username, ACCOUNT_PASSWORD)


@pytest.fixture(scope="module")
def student(platform: Platform, admin: str) -> str:
    username = f"it-sync-student-{uuid.uuid4().hex[:8]}"
    created = post(
        platform,
        admin,
        "/api/v1/admin/users",
        {
            "username": username,
            "password": ACCOUNT_PASSWORD,
            "display_name": "同步测试学生",
            "role": "student",
            "student_no": f"ITSYNC{uuid.uuid4().hex[:6]}",
            "identity_category": "本科生",
            "reason": "公开版本同步集成测试",
        },
    )
    assert created.status_code == 201, created.text
    return login(platform, username, ACCOUNT_PASSWORD)


def submit(platform: Platform, student: str, context: dict, content: str) -> int:
    created = post(
        platform,
        student,
        "/api/v1/consultations",
        {
            "type": "consultation",
            "topic_id": context["topic_id"],
            "unit_id": context["unit_id"],
            "content": content,
            "visibility": "public",
            "identity_visible_to_unit": True,
            "phone_included": False,
            "image_ids": [],
            "confirm_visibility": True,
        },
    )
    assert created.status_code == 201, created.text
    return int(created.json()["consultation_id"])


def claim_and_reply(platform: Platform, staff: str, consultation_id: int, reply: str) -> None:
    assert post(platform, staff, f"/api/v1/consultations/{consultation_id}/claim").status_code == 200
    response = post(
        platform, staff, f"/api/v1/consultations/{consultation_id}/final-reply", {"content": reply}
    )
    assert response.status_code == 200, response.text


def run_worker(platform: Platform) -> dict:
    response = httpx.post(
        f"{platform.url('notification')}/internal/workers/run", headers=INTERNAL, timeout=120
    )
    assert response.status_code == 200, response.text
    return response.json()


def ai_documents(platform: Platform, consultation_id: int) -> list[dict]:
    engine = sa.create_engine(platform.role_url("ai"))
    try:
        with engine.connect() as connection:
            rows = connection.execute(
                sa.text(
                    "SELECT version, is_active, question_text, reply_text, index_text "
                    "FROM knowledge_documents WHERE source_type = 'platform_public' "
                    "AND consultation_id = :cid ORDER BY version, id"
                ),
                {"cid": str(consultation_id)},
            ).mappings()
            return [dict(row) for row in rows]
    finally:
        engine.dispose()


def outbox(platform: Platform, consultation_id: int) -> list[dict]:
    engine = sa.create_engine(platform.role_url("consultation"))
    try:
        with engine.connect() as connection:
            rows = connection.execute(
                sa.text(
                    "SELECT event_type, payload FROM outbox_events WHERE aggregate_id = :cid ORDER BY id"
                ),
                {"cid": consultation_id},
            ).mappings()
            return [dict(row) for row in rows]
    finally:
        engine.dispose()


def messages(platform: Platform, token: str, **params) -> list[dict]:
    response = get(platform, token, "/api/v1/messages", params={**params, "page_size": 100})
    assert response.status_code == 200, response.text
    return response.json()["items"]


def test_rectification_is_public_and_syncs_ai_index(
    platform: Platform, staff: str, student: str, context: dict
) -> None:
    consultation_id = submit(
        platform, student, context, "图书馆自习室空调连续三天不制冷，希望尽快检修。"
    )
    claim_and_reply(platform, staff, consultation_id, "已安排维修并完成更换，空调恢复制冷。")

    docs = ai_documents(platform, consultation_id)
    assert not any(doc["is_active"] for doc in docs), "未运行 worker 前不应已写入 AI 索引"

    run_worker(platform)
    active = [doc for doc in ai_documents(platform, consultation_id) if doc["is_active"]]
    assert len(active) == 1
    assert "空调连续三天不制冷" in active[0]["question_text"]
    assert "空调恢复制冷" in active[0]["reply_text"]

    # 部门在已办结后主动追加整改：公开详情与 AI 语料都应包含整改说明（FR-07/FR-18）
    rectification = "已于次日更换压缩机，并完成全楼层空调巡检。"
    added = post(
        platform,
        staff,
        f"/api/v1/consultations/{consultation_id}/rectifications",
        {"description": rectification},
    )
    assert added.status_code in (200, 201), added.text

    public_detail = get(platform, student, f"/api/v1/public/consultations/{consultation_id}")
    assert public_detail.status_code == 200, public_detail.text
    body = public_detail.json()
    assert rectification in body["rectifications"]
    assert any(rectification in event["text"] for event in body["events"])

    events = outbox(platform, consultation_id)
    changed = [
        e for e in events if e["event_type"] == "consultation.publication.changed.v1"
    ]
    assert changed and changed[-1]["payload"]["action"] == "rectification"

    run_worker(platform)
    active = [doc for doc in ai_documents(platform, consultation_id) if doc["is_active"]]
    assert len(active) == 1
    assert rectification in active[0]["reply_text"]
    assert "已安排维修并完成更换，空调恢复制冷。" in active[0]["reply_text"]


def test_admin_redaction_notifies_questioner_and_updates_ai_index(
    platform: Platform, admin: str, staff: str, student: str, context: dict
) -> None:
    consultation_id = submit(
        platform,
        student,
        context,
        f"宿舍楼热水供应异常，可联系我 {PHONE}，希望后勤尽快检修并反馈。",
    )
    claim_and_reply(platform, staff, consultation_id, "热水管道已检修完成，供应恢复正常。")

    pending = get(
        platform, admin, "/api/v1/admin/sensitive-findings?status=pending&page_size=100"
    ).json()["items"]
    finding = next(
        item
        for item in pending
        if item["consultation_id"] == consultation_id and item["source_type"] == "public_content"
    )

    run_worker(platform)
    active = [doc for doc in ai_documents(platform, consultation_id) if doc["is_active"]]
    assert len(active) == 1 and PHONE in active[0]["question_text"]

    redacted_text = "宿舍楼热水供应异常，希望后勤尽快检修并反馈。"
    redacted = post(
        platform,
        admin,
        f"/api/v1/admin/sensitive-findings/{finding['id']}/redact",
        {"redacted_content": redacted_text, "reason": "隐藏公开正文中的个人联系电话"},
    )
    assert redacted.status_code == 200, redacted.text

    # 管理员确认打码后必须至少通知提问人（FR-21/ST-12/BR-25）
    events = outbox(platform, consultation_id)
    assert any(e["event_type"] == "consultation.privacy_decided.v1" for e in events)

    run_worker(platform)
    active = [doc for doc in ai_documents(platform, consultation_id) if doc["is_active"]]
    assert len(active) == 1
    assert PHONE not in active[0]["question_text"]
    assert PHONE not in active[0]["index_text"]
    assert active[0]["question_text"] == redacted_text

    privacy_messages = messages(platform, student, type="privacy_decided")
    assert any(m["consultation_id"] == consultation_id for m in privacy_messages)

    # 转受限：公开厅移出，AI 索引失效（另一条含手机号的公开咨询）
    second_id = submit(
        platform, student, context, f"图书馆座位预约系统故障，可联系 {PHONE} 反馈。"
    )
    claim_and_reply(platform, staff, second_id, "预约系统已恢复正常，可重新登录使用。")
    restrict_finding = next(
        item
        for item in get(
            platform, admin, "/api/v1/admin/sensitive-findings?status=pending&page_size=100"
        ).json()["items"]
        if item["consultation_id"] == second_id
    )
    run_worker(platform)
    assert any(doc["is_active"] for doc in ai_documents(platform, second_id))
    restricted = post(
        platform,
        admin,
        f"/api/v1/admin/sensitive-findings/{restrict_finding['id']}/restrict",
        {"reason": "仍含可识别个人信息，转为受限可见"},
    )
    assert restricted.status_code == 200, restricted.text
    run_worker(platform)
    assert not any(doc["is_active"] for doc in ai_documents(platform, second_id))
    assert get(platform, student, f"/api/v1/public/consultations/{second_id}").status_code == 404


def test_state_machine_guards_after_fixes(
    platform: Platform, admin: str, staff: str, student: str, context: dict
) -> None:
    # direct_close 仅限未认领待受理
    claimed_id = submit(platform, student, context, "教学楼走廊照明损坏，请安排检修更换。")
    assert post(platform, staff, f"/api/v1/consultations/{claimed_id}/claim").status_code == 200
    refused = post(
        platform,
        admin,
        f"/api/v1/admin/consultations/{claimed_id}/direct-close",
        {"reason": "管理员不能直接关闭已认领的咨询", "note": "尝试越权关闭"},
    )
    assert refused.status_code == 409, refused.text

    # 处理中不能确认已解决（仅已办结可确认）
    assert (
        post(
            platform,
            student,
            f"/api/v1/consultations/{claimed_id}/confirm-resolved",
        ).status_code
        == 409
    )

    # 已办结不能被作废
    replied = post(
        platform,
        staff,
        f"/api/v1/consultations/{claimed_id}/final-reply",
        {"content": "已更换照明灯管并测试正常。"},
    )
    assert replied.status_code == 200, replied.text
    assert (
        post(
            platform,
            admin,
            f"/api/v1/admin/consultations/{claimed_id}/void",
            {"reason": "已办结咨询不能作废"},
        ).status_code
        == 409
    )

    # 管理员对未认领咨询转办后状态必须进入处理中
    pending_id = submit(platform, student, context, "食堂窗口的菜单价格标注不清晰，建议整改。")
    staff_id = get(platform, staff, "/api/v1/auth/me").json()["user_id"]
    transferred = post(
        platform,
        admin,
        f"/api/v1/consultations/{pending_id}/transfer",
        {"target_user_id": staff_id, "reason": "管理员代为转给经办人办理"},
    )
    assert transferred.status_code == 200, transferred.text
    detail = get(platform, staff, f"/api/v1/unit/consultations/{pending_id}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["status"] == "processing"
    assert detail.json()["claimed_by"] == staff_id


def test_student_unresolved_rectification_returns_to_public_and_ai_after_reclose(
    platform: Platform, staff: str, student: str, context: dict
) -> None:
    consultation_id = submit(platform, student, context, "实验楼饮水机出水有异味，请尽快检查。")
    claim_and_reply(platform, staff, consultation_id, "已清洗水箱并更换滤芯。")

    feedback = "异味仍然存在，问题没有解决，请继续检修。"
    response = post(
        platform,
        student,
        f"/api/v1/consultations/{consultation_id}/rectifications",
        {"description": feedback},
    )
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "processing"
    assert get(platform, student, f"/api/v1/public/consultations/{consultation_id}").status_code == 404

    reply = post(
        platform,
        staff,
        f"/api/v1/consultations/{consultation_id}/final-reply",
        {"content": "已更换整机并完成水质检测，结果合格。"},
    )
    assert reply.status_code == 200, reply.text
    public = get(platform, student, f"/api/v1/public/consultations/{consultation_id}").json()
    assert feedback in public["rectifications"]
    assert "已更换整机并完成水质检测" in public["answer"]

    run_worker(platform)
    active = [doc for doc in ai_documents(platform, consultation_id) if doc["is_active"]]
    assert len(active) == 1
    assert feedback in active[0]["reply_text"]
    assert "已更换整机并完成水质检测" in active[0]["reply_text"]


def test_edit_history_and_upload_content_validation(
    platform: Platform, staff: str, student: str, context: dict
) -> None:
    consultation_id = submit(platform, student, context, "教学楼空调不制冷，请后勤安排检修。")
    edited = patch(
        platform,
        student,
        f"/api/v1/consultations/{consultation_id}",
        {"content": "教学楼空调不制冷，请后勤安排检修，已影响正常上课。"},
    )
    assert edited.status_code == 200, edited.text

    engine = sa.create_engine(platform.role_url("consultation"))
    try:
        with engine.connect() as connection:
            row = connection.execute(
                sa.text(
                    "SELECT payload FROM timeline_events WHERE consultation_id = :cid "
                    "AND event_type = 'edited' ORDER BY id DESC LIMIT 1"
                ),
                {"cid": consultation_id},
            ).scalar_one()
    finally:
        engine.dispose()
    assert row["before_value"]["content"].startswith("教学楼空调不制冷，请后勤安排检修。")
    assert row["after_value"]["content"].endswith("已影响正常上课。")

    # 伪造 MIME 的非图片字节应被拒绝（QN-05）
    fake = httpx.post(
        f"{platform.gateway_url}/api/v1/images",
        headers=auth(student),
        files={"file": ("fake.png", b"not a png file at all", "image/png")},
        timeout=20,
    )
    assert fake.status_code == 415, fake.text

    # 移除的图片保留元数据并标记 removed_at，不再出现在详情中
    png = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
        b"\x00\x00\x00\rIDATx\x9cc\xf8\xcf\xc0\xf0\x1f\x00\x05\x00\x01\xff\x89\x99=\x1d\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    upload = httpx.post(
        f"{platform.gateway_url}/api/v1/images",
        headers=auth(student),
        files={"file": ("ok.png", png, "image/png")},
        timeout=20,
    )
    assert upload.status_code == 201, upload.text
    image_id = upload.json()["image_id"]
    with_image = submit(platform, student, context, "食堂餐具回收处排队较长，建议增设窗口。")
    assert (
        patch(
            platform,
            student,
            f"/api/v1/consultations/{with_image}",
            {"image_ids": [image_id]},
        ).status_code
        == 200
    )
    assert (
        patch(
            platform,
            student,
            f"/api/v1/consultations/{with_image}",
            {"image_ids": []},
        ).status_code
        == 200
    )
    detail = get(platform, student, f"/api/v1/me/consultations/{with_image}").json()
    assert detail["images"] == []
    engine = sa.create_engine(platform.role_url("consultation"))
    try:
        with engine.connect() as connection:
            removed_at = connection.execute(
                sa.text("SELECT removed_at FROM attachments WHERE id = :id"), {"id": image_id}
            ).scalar_one()
    finally:
        engine.dispose()
    assert removed_at is not None
