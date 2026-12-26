"""F03／F04 咨询提交、公开大厅与单位办理：真实进程＋真实 PostgreSQL 的接口与规则测试。

覆盖需求 FR-05—FR-16、FR-21/22、BR-07—BR-21／BR-31 的主要行为：四类提交、字段与图片约束、
公开范围二次确认、我的咨询与公开厅分页、认领／进展／答复／联系／评价／整改／关闭、
管理员带原因操作、常见问题标记与隐私打码。请求经网关（浏览器路径），内部接口走服务直连；
数据库只用于核对 outbox 与公开版本（不绕过业务接口改状态）。
"""

import base64
import json as jsonlib
import uuid

import httpx
import pytest
import sqlalchemy as sa

from conftest import Platform, ensure_topic_unit

INTERNAL = {"X-Internal-Token": "integration-test-internal-token"}
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8AAAwAB/wGEhwcAAAAASUVORK5CYII="
)
STAFF_PASSWORD = "it-staff-password-123"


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


def post(
    platform: Platform, token: str, path: str, payload: dict | None = None
) -> httpx.Response:
    return httpx.post(
        f"{platform.gateway_url}{path}",
        headers=auth(token),
        json=payload if payload is not None else {},
        timeout=15,
    )


def patch(platform: Platform, token: str, path: str, payload: dict) -> httpx.Response:
    return httpx.patch(
        f"{platform.gateway_url}{path}", headers=auth(token), json=payload, timeout=15
    )


def upload_image(
    platform: Platform,
    token: str,
    *,
    content_type: str = "image/png",
    content: bytes | None = None,
) -> httpx.Response:
    return httpx.post(
        f"{platform.gateway_url}/api/v1/images",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": ("shot.png", content if content is not None else PNG, content_type)},
        timeout=15,
    )


@pytest.fixture(scope="module")
def admin(platform: Platform) -> str:
    return login(platform, platform.seed_admin, platform.seed_admin_password)


@pytest.fixture(scope="module")
def student_one(platform: Platform) -> str:
    return login(platform, "student01")


@pytest.fixture(scope="module")
def student_two(platform: Platform) -> str:
    return login(platform, "student02")


@pytest.fixture(scope="module")
def directory_context(platform: Platform, admin: str) -> dict:
    units = get(platform, admin, "/api/v1/units?page_size=100").json()["items"]
    active = [unit for unit in units if unit["is_active"]]
    topics = get(platform, admin, "/api/v1/topics?page_size=100").json()["items"]
    assert len(active) >= 2 and topics, "目录种子数据不足，无法验证跨单位场景"
    context = {"unit_a": active[0]["id"], "unit_b": active[1]["id"], "topic": topics[0]["id"]}
    ensure_topic_unit(
        platform, admin, topic_id=context["topic"], unit_id=context["unit_a"]
    )
    ensure_topic_unit(
        platform, admin, topic_id=context["topic"], unit_id=context["unit_b"]
    )
    return context


def create_staff(platform: Platform, admin_token: str, *, unit_id: int, label: str) -> str:
    username = f"it-staff-{uuid.uuid4().hex[:8]}"
    response = post(
        platform,
        admin_token,
        "/api/v1/admin/users",
        {
            "username": username,
            "password": STAFF_PASSWORD,
            "display_name": f"集成测试经办{label}",
            "role": "staff",
            "unit_id": unit_id,
            "identity_category": "工作人员",
            "reason": "集成测试创建经办人员",
        },
    )
    assert response.status_code == 201, response.text
    return login(platform, username, STAFF_PASSWORD)


@pytest.fixture(scope="module")
def staff_a(platform: Platform, admin: str, directory_context: dict) -> str:
    return create_staff(platform, admin, unit_id=directory_context["unit_a"], label="甲一")


@pytest.fixture(scope="module")
def staff_a2(platform: Platform, admin: str, directory_context: dict) -> str:
    return create_staff(platform, admin, unit_id=directory_context["unit_a"], label="甲二")


@pytest.fixture(scope="module")
def staff_b(platform: Platform, admin: str, directory_context: dict) -> str:
    return create_staff(platform, admin, unit_id=directory_context["unit_b"], label="乙")


def submit(
    platform: Platform,
    token: str,
    context: dict,
    *,
    visibility: str = "restricted",
    kind: str = "consultation",
    image_ids: list[int] | None = None,
    **overrides,
) -> httpx.Response:
    payload = {
        "type": kind,
        "topic_id": context["topic"],
        "unit_id": context["unit_a"],
        "content": "教学楼的空调连续三天不制冷，希望后勤尽快检修。",
        "visibility": visibility,
        "identity_visible_to_unit": True,
        "phone_included": False,
        "image_ids": image_ids or [],
        "confirm_visibility": True,
        **overrides,
    }
    return post(platform, token, "/api/v1/consultations", payload)


def submitted_id(platform: Platform, token: str, context: dict, **kwargs) -> int:
    response = submit(platform, token, context, **kwargs)
    assert response.status_code == 201, response.text
    return response.json()["consultation_id"]


def closed_public_consultation(
    platform: Platform, student: str, staff: str, context: dict, **kwargs
) -> int:
    consultation_id = submitted_id(platform, student, context, visibility="public", **kwargs)
    assert post(platform, staff, f"/api/v1/consultations/{consultation_id}/claim").status_code == 200
    reply = post(
        platform,
        staff,
        f"/api/v1/consultations/{consultation_id}/final-reply",
        {"content": "已安排维修并完成更换，空调恢复制冷。"},
    )
    assert reply.status_code == 200, reply.text
    return consultation_id


def outbox_events(platform: Platform, consultation_id: int) -> list[dict]:
    engine = sa.create_engine(platform.role_url("consultation"))
    try:
        with engine.connect() as connection:
            rows = connection.execute(
                sa.text(
                    "SELECT event_type, payload FROM outbox_events "
                    "WHERE aggregate_id = :id ORDER BY id"
                ),
                {"id": consultation_id},
            ).all()
    finally:
        engine.dispose()
    return [{"event_type": row[0], "payload": row[1]} for row in rows]


def public_content_of(platform: Platform, consultation_id: int) -> str:
    engine = sa.create_engine(platform.role_url("consultation"))
    try:
        with engine.connect() as connection:
            value = connection.execute(
                sa.text("SELECT public_content FROM consultations WHERE id = :id"),
                {"id": consultation_id},
            ).scalar()
    finally:
        engine.dispose()
    assert value is not None
    return str(value)


def test_student_submits_with_image_and_can_read_own_record(
    platform: Platform, student_one: str, directory_context: dict
) -> None:
    image = upload_image(platform, student_one)
    assert image.status_code == 201, image.text
    image_body = image.json()
    assert image_body["url"].startswith("/api/v1/images/")

    headers = {**auth(student_one), "Idempotency-Key": f"it-{uuid.uuid4().hex}"}
    payload = {
        "type": "repair",
        "topic_id": directory_context["topic"],
        "unit_id": directory_context["unit_a"],
        "content": "宿舍楼三楼的热水器不出热水，晚上洗漱很不方便。",
        "visibility": "restricted",
        "identity_visible_to_unit": True,
        "phone_included": False,
        "image_ids": [image_body["image_id"]],
        "confirm_visibility": True,
    }
    first = httpx.post(
        f"{platform.gateway_url}/api/v1/consultations", headers=headers, json=payload, timeout=15
    )
    assert first.status_code == 201, first.text
    consultation_id = first.json()["consultation_id"]
    assert first.json()["status"] == "pending"

    replay = httpx.post(
        f"{platform.gateway_url}/api/v1/consultations", headers=headers, json=payload, timeout=15
    )
    assert replay.status_code == 201
    assert replay.json()["consultation_id"] == consultation_id

    conflict = httpx.post(
        f"{platform.gateway_url}/api/v1/consultations",
        headers=headers,
        json={**payload, "content": "换了正文但复用了同一个幂等键，应当被拒绝。"},
        timeout=15,
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "IDEMPOTENCY_CONFLICT"

    mine = get(platform, student_one, "/api/v1/me/consultations?page_size=100")
    assert mine.status_code == 200
    assert any(item["id"] == consultation_id for item in mine.json()["items"])

    detail = get(platform, student_one, f"/api/v1/me/consultations/{consultation_id}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["content"] == payload["content"]
    assert body["images"][0]["image_id"] == image_body["image_id"]
    assert body["student_status"] == "pending"
    assert body["events"][0]["event_type"] == "created"

    image_read = httpx.get(
        f"{platform.gateway_url}{image_body['url']}",
        headers={"Authorization": f"Bearer {student_one}"},
        timeout=15,
    )
    assert image_read.status_code == 200
    assert image_read.headers["content-type"].startswith("image/")


def test_submit_rejects_invalid_fields_and_foreign_images(
    platform: Platform, student_one: str, student_two: str, directory_context: dict
) -> None:
    not_confirmed = submit(platform, student_one, directory_context, confirm_visibility=False)
    assert not_confirmed.status_code == 422
    assert "field_errors" in not_confirmed.json()

    short_content = submit(platform, student_one, directory_context, content="太短")
    assert short_content.status_code == 422

    unknown_topic = submit(platform, student_one, directory_context, topic_id=99_999_999)
    assert unknown_topic.status_code == 404

    other_image = upload_image(platform, student_two)
    assert other_image.status_code == 201
    foreign = submit(
        platform, student_one, directory_context, image_ids=[other_image.json()["image_id"]]
    )
    assert foreign.status_code == 403

    bad_key = httpx.post(
        f"{platform.gateway_url}/api/v1/consultations",
        headers={**auth(student_one), "Idempotency-Key": "short"},
        json={
            "type": "consultation",
            "topic_id": directory_context["topic"],
            "unit_id": directory_context["unit_a"],
            "content": "幂等键长度不足的请求应当被拒绝。",
            "visibility": "restricted",
            "confirm_visibility": True,
        },
        timeout=15,
    )
    assert bad_key.status_code == 400
    assert bad_key.json()["code"] == "IDEMPOTENCY_KEY_INVALID"

    unsupported_image = upload_image(platform, student_one, content_type="image/gif")
    assert unsupported_image.status_code == 415

    assert submit(platform, student_one, directory_context, type="unknown").status_code == 422


def test_submit_requires_active_topic_unit_association(
    platform: Platform,
    admin: str,
    student_one: str,
    directory_context: dict,
) -> None:
    created_topic = post(
        platform,
        admin,
        "/api/v1/topics",
        {
            "code": f"it-assoc-{uuid.uuid4().hex[:8]}",
            "name": f"关联校验主题{uuid.uuid4().hex[:6]}",
            "description": "集成测试主题—单位关联校验",
            "sort_order": 900,
            "reason": "集成测试创建关联校验主题",
        },
    )
    assert created_topic.status_code == 201, created_topic.text
    topic_id = int(created_topic.json()["id"])

    units = get(platform, admin, "/api/v1/units?page_size=100").json()["items"]
    target = next(
        unit
        for unit in units
        if unit["is_active"]
        and unit["id"] not in {directory_context["unit_a"], directory_context["unit_b"]}
    )

    def link(active: bool, reason: str) -> httpx.Response:
        return httpx.put(
            f"{platform.gateway_url}/api/v1/topic-units",
            headers=auth(admin),
            json={
                "topic_id": topic_id,
                "unit_id": target["id"],
                "is_active": active,
                "reason": reason,
            },
            timeout=15,
        )

    unassociated = submit(
        platform,
        student_one,
        directory_context,
        topic_id=topic_id,
        unit_id=target["id"],
    )
    assert unassociated.status_code == 422, unassociated.text
    assert unassociated.json()["code"] == "VALIDATION_FAILED"
    assert "unit_id" in unassociated.json()["field_errors"]

    created_link = link(False, "集成测试创建停用关联")
    assert created_link.status_code == 200, created_link.text
    hidden = get(platform, student_one, f"/api/v1/topic-units?topic_id={topic_id}")
    assert hidden.status_code == 200 and hidden.json()["total"] == 0
    inactive = submit(
        platform,
        student_one,
        directory_context,
        topic_id=topic_id,
        unit_id=target["id"],
    )
    assert inactive.status_code == 422, inactive.text
    assert "unit_id" in inactive.json()["field_errors"]

    activated = link(True, "集成测试启用主题—单位关联")
    assert activated.status_code == 200, activated.text
    listed = get(platform, student_one, f"/api/v1/topic-units?topic_id={topic_id}")
    assert listed.status_code == 200 and listed.json()["total"] == 1
    accepted = submit(
        platform,
        student_one,
        directory_context,
        topic_id=topic_id,
        unit_id=target["id"],
    )
    assert accepted.status_code == 201, accepted.text


def test_upload_rejects_image_over_one_megabyte(platform: Platform, student_one: str) -> None:
    """FR-04：服务端按压缩后 1MB 硬上限兜底，拒绝未压缩的超限原图。"""

    oversized = PNG + b"x" * (1024 * 1024)
    response = upload_image(platform, student_one, content=oversized)
    assert response.status_code == 413, response.text
    assert "1 MB" in response.json()["message"]


def test_other_student_cannot_see_or_change(
    platform: Platform, student_one: str, student_two: str, directory_context: dict
) -> None:
    consultation_id = submitted_id(platform, student_one, directory_context)
    assert get(platform, student_two, f"/api/v1/me/consultations/{consultation_id}").status_code == 404
    assert (
        patch(
            platform, student_two, f"/api/v1/consultations/{consultation_id}", {"content": "他人不能改的正文内容。"}
        ).status_code
        == 404
    )
    assert (
        post(
            platform,
            student_two,
            f"/api/v1/consultations/{consultation_id}/cancel",
            {"reason": "不是本人仍要取消"},
        ).status_code
        == 404
    )


def test_unclaimed_record_can_be_edited_and_cancelled(
    platform: Platform, student_one: str, directory_context: dict
) -> None:
    consultation_id = submitted_id(platform, student_one, directory_context)
    changed = patch(
        platform,
        student_one,
        f"/api/v1/consultations/{consultation_id}",
        {"content": "补充说明：问题从周一早上开始出现。"},
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["content"].startswith("补充说明")
    assert changed.json()["visibility"] == "restricted"
    # FR-05/BR-06：提交后学生不能自行改变公开范围，二次确认只在提交时生效。
    assert (
        patch(
            platform,
            student_one,
            f"/api/v1/consultations/{consultation_id}",
            {"content": "尝试变更公开范围。", "visibility": "public"},
        ).status_code
        == 422
    )

    appended = post(
        platform,
        student_one,
        f"/api/v1/consultations/{consultation_id}/messages",
        {"content": "再补充一张现场照片。"},
    )
    assert appended.status_code == 200, appended.text

    cancelled = post(
        platform,
        student_one,
        f"/api/v1/consultations/{consultation_id}/cancel",
        {"reason": "问题已自行解决"},
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"

    again = patch(
        platform, student_one, f"/api/v1/consultations/{consultation_id}", {"content": "取消后不能再改的正文。"}
    )
    assert again.status_code == 409
    assert get(platform, student_one, f"/api/v1/me/consultations/{consultation_id}").json()[
        "status"
    ] == "cancelled"


def test_public_hall_only_shows_closed_public_records(
    platform: Platform,
    student_one: str,
    staff_a: str,
    directory_context: dict,
) -> None:
    pending_public = submitted_id(platform, student_one, directory_context, visibility="public")
    assert get(platform, student_one, f"/api/v1/public/consultations/{pending_public}").status_code == 404
    listing = get(platform, student_one, "/api/v1/public/consultations?page_size=100")
    assert listing.status_code == 200
    assert all(item["id"] != pending_public for item in listing.json()["items"])

    restricted = submitted_id(platform, student_one, directory_context, visibility="restricted")
    assert post(platform, staff_a, f"/api/v1/consultations/{restricted}/claim").status_code == 200
    assert (
        post(
            platform,
            staff_a,
            f"/api/v1/consultations/{restricted}/final-reply",
            {"content": "受限咨询的答复不会进入公开厅。"},
        ).status_code
        == 200
    )
    assert get(platform, student_one, f"/api/v1/public/consultations/{restricted}").status_code == 404

    public_closed = closed_public_consultation(platform, student_one, staff_a, directory_context)
    detail = get(platform, student_one, f"/api/v1/public/consultations/{public_closed}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["question"].startswith("教学楼的空调")
    assert body["answer"].startswith("已安排维修")
    text = jsonlib.dumps(body, ensure_ascii=False)
    assert "13900000001" not in text and "20260001" not in text and "学生一号" not in text

    filtered = get(platform, student_one, "/api/v1/public/consultations?type=repair&page_size=100")
    assert filtered.status_code == 200
    assert all(item["type"] == "repair" for item in filtered.json()["items"])

    bad_tab = get(platform, student_one, "/api/v1/public/consultations?tab=bogus")
    assert bad_tab.status_code == 422


def test_claim_flow_and_student_visible_status(
    platform: Platform,
    student_one: str,
    staff_a: str,
    staff_a2: str,
    staff_b: str,
    directory_context: dict,
) -> None:
    consultation_id = submitted_id(platform, student_one, directory_context)

    assert get(platform, staff_b, f"/api/v1/unit/consultations/{consultation_id}").status_code == 404
    assert (
        get(platform, staff_b, "/api/v1/unit/consultations?page_size=100").json()["items"] == []
        or all(
            item["id"] != consultation_id
            for item in get(platform, staff_b, "/api/v1/unit/consultations?page_size=100").json()["items"]
        )
    )

    claimed = post(platform, staff_a, f"/api/v1/consultations/{consultation_id}/claim")
    assert claimed.status_code == 200, claimed.text
    assert claimed.json()["status"] == "processing"

    detail = get(platform, student_one, f"/api/v1/me/consultations/{consultation_id}").json()
    assert detail["student_status"] == "processing"
    assert detail["claimed"] is True

    again = post(platform, staff_a2, f"/api/v1/consultations/{consultation_id}/claim")
    assert again.status_code == 409

    assert (
        patch(
            platform, student_one, f"/api/v1/consultations/{consultation_id}", {"content": "认领后不能再改原文。"}
        ).status_code
        == 409
    )
    assert (
        post(
            platform,
            student_one,
            f"/api/v1/consultations/{consultation_id}/cancel",
            {"reason": "认领后不能取消"},
        ).status_code
        == 409
    )
    appended = post(
        platform,
        student_one,
        f"/api/v1/consultations/{consultation_id}/messages",
        {"content": "补充：维修人员已经联系过我。"},
    )
    assert appended.status_code == 200

    due = get(platform, staff_a, f"/api/v1/unit/consultations/{consultation_id}").json()
    assert due["stage_due_at"] is not None
    assert due["phone"] is None
    assert due["student"]["student_no"] == "20260001"


def test_progress_reply_and_public_version(
    platform: Platform, student_one: str, staff_a: str, directory_context: dict
) -> None:
    consultation_id = submitted_id(platform, student_one, directory_context, visibility="public")
    assert post(platform, staff_a, f"/api/v1/consultations/{consultation_id}/claim").status_code == 200

    progress = post(
        platform,
        staff_a,
        f"/api/v1/consultations/{consultation_id}/progress",
        {"content": "已联系后勤维修班组，预计两天内上门。"},
    )
    assert progress.status_code == 200
    timeline = get(platform, student_one, f"/api/v1/me/consultations/{consultation_id}").json()["events"]
    assert any(event["text"] == "已联系后勤维修班组，预计两天内上门。" for event in timeline)

    reply = post(
        platform,
        staff_a,
        f"/api/v1/consultations/{consultation_id}/final-reply",
        {"content": "空调已完成加氟并更换电容，运行正常。"},
    )
    assert reply.status_code == 200
    assert reply.json()["status"] == "closed"

    public_detail = get(platform, student_one, f"/api/v1/public/consultations/{consultation_id}")
    assert public_detail.status_code == 200
    public_body = public_detail.json()
    assert public_body["answer"] == "空调已完成加氟并更换电容，运行正常。"
    event_types = {event["event_type"] for event in public_body["events"]}
    assert "progress" in event_types and "final_reply" in event_types

    repeated = post(
        platform,
        staff_a,
        f"/api/v1/consultations/{consultation_id}/final-reply",
        {"content": "重复给出最终答复应被拒绝。"},
    )
    assert repeated.status_code == 409

    events = outbox_events(platform, consultation_id)
    kinds = [event["event_type"] for event in events]
    assert "consultation.created.v1" in kinds
    assert "consultation.assigned_or_claimed.v1" in kinds
    assert "consultation.replied.v1" in kinds
    assert "consultation.publication.changed.v1" in kinds
    for event in events:
        assert "phone" not in jsonlib.dumps(event["payload"])


def test_progress_and_reply_public_version_can_differ_from_internal(
    platform: Platform, student_one: str, staff_a: str, directory_context: dict
) -> None:
    consultation_id = submitted_id(
        platform, student_one, directory_context, visibility="public"
    )
    assert post(platform, staff_a, f"/api/v1/consultations/{consultation_id}/claim").status_code == 200
    internal_progress = "内部进展：已联系维修班组并核对值班记录。"
    public_progress = "公开进展：已联系维修班组，预计两天内上门处理。"
    invalid = post(
        platform,
        staff_a,
        f"/api/v1/consultations/{consultation_id}/progress",
        {"content": "有效进展内容", "public_body": "短"},
    )
    assert invalid.status_code == 422
    progress = post(
        platform,
        staff_a,
        f"/api/v1/consultations/{consultation_id}/progress",
        {"content": internal_progress, "public_body": public_progress},
    )
    assert progress.status_code == 200, progress.text

    internal_reply = "内部答复：已更换故障电容并完成线路复测，内部工单编号 A-01。"
    public_reply = "公开答复：空调已完成检修并恢复正常运行。"
    reply = post(
        platform,
        staff_a,
        f"/api/v1/consultations/{consultation_id}/final-reply",
        {"content": internal_reply, "public_body": public_reply},
    )
    assert reply.status_code == 200, reply.text

    public_body = get(
        platform, student_one, f"/api/v1/public/consultations/{consultation_id}"
    ).json()
    assert public_body["answer"] == public_reply
    progress_texts = [
        event["text"]
        for event in public_body["events"]
        if event["event_type"] == "progress"
    ]
    assert public_progress in progress_texts
    public_text = jsonlib.dumps(public_body, ensure_ascii=False)
    assert internal_progress not in public_text
    assert internal_reply not in public_text

    staff_detail = _unit_consultation(platform, staff_a, consultation_id)
    progress_event = next(
        event for event in staff_detail["events"] if event["event_type"] == "progress"
    )
    assert progress_event["body"] == internal_progress
    assert progress_event["public_body"] == public_progress
    reply_event = next(
        event for event in staff_detail["events"] if event["event_type"] == "final_reply"
    )
    assert reply_event["body"] == internal_reply
    assert reply_event["public_body"] == public_reply
    assert staff_detail["final_reply"] == public_reply


def test_phone_snapshot_and_contact_rules(
    platform: Platform,
    student_one: str,
    staff_a: str,
    staff_a2: str,
    student_two: str,
    directory_context: dict,
) -> None:
    with_phone = submitted_id(
        platform, student_one, directory_context, phone_included=True, identity_visible_to_unit=True
    )
    student_detail = get(platform, student_one, f"/api/v1/me/consultations/{with_phone}").json()
    assert student_detail["phone"] == "13900000001"

    assert post(platform, staff_a, f"/api/v1/consultations/{with_phone}/claim").status_code == 200
    handler_view = get(platform, staff_a, f"/api/v1/unit/consultations/{with_phone}").json()
    assert handler_view["phone"] == "13900000001"

    phone_read = get(platform, staff_a, f"/api/v1/consultations/{with_phone}/phone")
    assert phone_read.status_code == 200
    assert phone_read.json()["phone"] == "13900000001"

    other_handler = get(platform, staff_a2, f"/api/v1/consultations/{with_phone}/phone")
    assert other_handler.status_code == 403
    assert get(platform, student_two, f"/api/v1/consultations/{with_phone}/phone").status_code == 404

    contact = post(
        platform,
        staff_a,
        f"/api/v1/consultations/{with_phone}/contact-records",
        {"method": "phone", "result": "已电话联系，约定上门时间。", "is_public": True},
    )
    assert contact.status_code == 201, contact.text

    anonymous = submitted_id(
        platform,
        student_one,
        directory_context,
        phone_included=True,
        identity_visible_to_unit=False,
    )
    assert post(platform, staff_a, f"/api/v1/consultations/{anonymous}/claim").status_code == 200
    assert get(platform, staff_a, f"/api/v1/consultations/{anonymous}/phone").status_code == 403
    denied = post(
        platform,
        staff_a,
        f"/api/v1/consultations/{anonymous}/contact-records",
        {"method": "phone", "result": "匿名咨询不能电话联系。", "is_public": False},
    )
    assert denied.status_code == 403
    anonymous_detail = get(platform, staff_a, f"/api/v1/unit/consultations/{anonymous}").json()
    assert anonymous_detail["phone"] is None
    assert anonymous_detail["student"] is None

    no_phone = submitted_id(platform, student_one, directory_context, phone_included=False)
    assert post(platform, staff_a, f"/api/v1/consultations/{no_phone}/claim").status_code == 200
    assert (
        post(
            platform,
            staff_a,
            f"/api/v1/consultations/{no_phone}/contact-records",
            {"method": "phone", "result": "未带入电话时的电话联系。", "is_public": False},
        ).status_code
        == 409
    )
    assert (
        post(
            platform,
            staff_a,
            f"/api/v1/consultations/{no_phone}/contact-records",
            {"method": "onsite", "result": "已上门查看现场。", "is_public": True},
        ).status_code
        == 201
    )


def test_owner_sees_public_and_non_public_contact_results_in_detail_and_timeline(
    platform: Platform,
    student_one: str,
    staff_a: str,
    student_two: str,
    directory_context: dict,
) -> None:
    cid = submitted_id(
        platform,
        student_one,
        directory_context,
        visibility="public",
        phone_included=True,
        identity_visible_to_unit=True,
    )
    assert post(platform, staff_a, f"/api/v1/consultations/{cid}/claim").status_code == 200
    private_result = "非公开联系结果：已通过短信单独告知办理进度。"
    public_result = "公开联系结果：已电话与学生约定上门检修时间。"
    private_contact = post(
        platform,
        staff_a,
        f"/api/v1/consultations/{cid}/contact-records",
        {"method": "sms", "result": private_result, "is_public": False},
    )
    assert private_contact.status_code == 201, private_contact.text
    public_contact = post(
        platform,
        staff_a,
        f"/api/v1/consultations/{cid}/contact-records",
        {"method": "phone", "result": public_result, "is_public": True},
    )
    assert public_contact.status_code == 201, public_contact.text

    owner_resp = get(platform, student_one, f"/api/v1/me/consultations/{cid}")
    assert owner_resp.status_code == 200
    owner = owner_resp.json()
    assert [r["method"] for r in owner["contact_records"]] == ["sms", "phone"]
    assert [r["result"] for r in owner["contact_records"]] == [private_result, public_result]
    assert [r["is_public"] for r in owner["contact_records"]] == [False, True]
    for record in owner["contact_records"]:
        assert set(record) == {"id", "method", "result", "is_public", "created_at"}
    assert "13900000001" not in jsonlib.dumps(owner["contact_records"], ensure_ascii=False)

    contact_events = [e for e in owner["events"] if e["event_type"] == "contact_record"]
    assert len(contact_events) == 2
    assert [e["text"] for e in contact_events] == [private_result, public_result]
    assert [e["method"] for e in contact_events] == ["sms", "phone"]
    assert [e["is_public"] for e in contact_events] == [False, True]
    assert "13900000001" not in jsonlib.dumps(contact_events, ensure_ascii=False)

    # 非本人学生仍不能通过我的咨询详情看到联系结果（404 不泄露存在）。
    assert get(platform, student_two, f"/api/v1/me/consultations/{cid}").status_code == 404

    # 公开咨询办结后，公开详情只含公开联系结果与公开联系事件，不含非公开内容与电话。
    reply = post(
        platform,
        staff_a,
        f"/api/v1/consultations/{cid}/final-reply",
        {"content": "已按约定完成检修，空调恢复正常制冷。"},
    )
    assert reply.status_code == 200, reply.text
    public_resp = get(platform, student_two, f"/api/v1/public/consultations/{cid}")
    assert public_resp.status_code == 200
    public = public_resp.json()
    assert len(public["contact_records"]) == 1
    assert public["contact_records"][0]["method"] == "phone"
    assert public["contact_records"][0]["result"] == public_result
    assert public["contact_records"][0]["is_public"] is True
    public_contact_events = [e for e in public["events"] if e["event_type"] == "contact_record"]
    assert len(public_contact_events) == 1
    assert public_contact_events[0]["text"] == public_result
    public_blob = jsonlib.dumps(public, ensure_ascii=False)
    assert private_result not in public_blob
    assert "13900000001" not in public_blob


def test_evaluation_once_and_follow_up(
    platform: Platform, student_one: str, student_two: str, staff_a: str, directory_context: dict
) -> None:
    consultation_id = closed_public_consultation(platform, student_one, staff_a, directory_context)

    early = post(
        platform,
        student_one,
        f"/api/v1/consultations/{submitted_id(platform, student_one, directory_context)}/evaluations",
        {"rating": 4, "comment": "尚未办结不能评价。", "is_public": False},
    )
    assert early.status_code == 409

    first = post(
        platform,
        student_one,
        f"/api/v1/consultations/{consultation_id}/evaluations",
        {"rating": 5, "comment": "处理很快，谢谢。", "is_public": True},
    )
    assert first.status_code == 201, first.text
    duplicate = post(
        platform,
        student_one,
        f"/api/v1/consultations/{consultation_id}/evaluations",
        {"rating": 3, "comment": "想改评价但接口不允许。", "is_public": False},
    )
    assert duplicate.status_code == 409

    follow_up = post(
        platform,
        student_one,
        f"/api/v1/consultations/{consultation_id}/evaluations/follow-up",
        {"rating": 4, "comment": "补充：温度还有一点波动。", "is_public": False},
    )
    assert follow_up.status_code == 201
    assert (
        post(
            platform,
            student_one,
            f"/api/v1/consultations/{consultation_id}/evaluations/follow-up",
            {"rating": 5, "comment": "再次追评应被拒绝。", "is_public": True},
        ).status_code
        == 409
    )
    assert (
        post(
            platform,
            student_two,
            f"/api/v1/consultations/{consultation_id}/evaluations",
            {"rating": 5, "comment": "别人不能评价。", "is_public": True},
        ).status_code
        == 404
    )

    public_body = get(platform, student_one, f"/api/v1/public/consultations/{consultation_id}").json()
    public_comments = [item["comment"] for item in public_body["evaluations"]]
    assert "处理很快，谢谢。" in public_comments
    assert "补充：温度还有一点波动。" not in public_comments

    mine = get(platform, student_one, f"/api/v1/me/consultations/{consultation_id}").json()
    assert len(mine["evaluations"]) == 2


def test_rectification_loop_and_confirm_resolved(
    platform: Platform, student_one: str, staff_a: str, directory_context: dict
) -> None:
    consultation_id = closed_public_consultation(platform, student_one, staff_a, directory_context)

    unresolved = post(
        platform,
        student_one,
        f"/api/v1/consultations/{consultation_id}/rectifications",
        {"description": "维修后第二天又不制冷了。"},
    )
    assert unresolved.status_code == 201, unresolved.text
    assert unresolved.json()["status"] == "processing"

    assert (
        post(
            platform,
            staff_a,
            f"/api/v1/consultations/{consultation_id}/close",
            {"note": "学生反馈未解决时不得关闭，应由接口拒绝。"},
        ).status_code
        == 409
    )

    reply = post(
        platform,
        staff_a,
        f"/api/v1/consultations/{consultation_id}/final-reply",
        {"content": "已更换压缩机并复测，制冷正常。"},
    )
    assert reply.status_code == 200
    detail = get(platform, student_one, f"/api/v1/me/consultations/{consultation_id}").json()
    assert detail["rectifications"][-1]["resolution"] == "已更换压缩机并复测，制冷正常。"

    confirmed = post(
        platform, student_one, f"/api/v1/consultations/{consultation_id}/confirm-resolved"
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["status"] == "closed"

    assert (
        post(
            platform,
            student_one,
            "/api/v1/consultations/0/confirm-resolved",
        ).status_code
        == 404
    )


def test_unit_proactive_rectification_keeps_closed_status(
    platform: Platform, student_one: str, staff_a: str, staff_a2: str, directory_context: dict
) -> None:
    """ST-10：部门主动追加整改保持已办结；学生反馈未解决仍回到处理中。"""
    consultation_id = closed_public_consultation(platform, student_one, staff_a, directory_context)
    detail = get(platform, staff_a, f"/api/v1/unit/consultations/{consultation_id}").json()
    assert detail["status"] == "closed"

    assert (
        post(
            platform,
            staff_a2,
            f"/api/v1/consultations/{consultation_id}/rectifications",
            {"description": "非当前经办人不应提交单位主动整改。"},
        ).status_code
        == 403
    )

    stale = post(
        platform,
        staff_a,
        f"/api/v1/consultations/{consultation_id}/rectifications",
        {"description": "过期版本应被拒绝。", "expected_version": detail["row_version"] + 1},
    )
    assert stale.status_code == 409

    response = httpx.post(
        f"{platform.gateway_url}/api/v1/consultations/{consultation_id}/rectifications",
        headers={
            **auth(staff_a),
            "Idempotency-Key": f"rectify-unit-{uuid.uuid4().hex}",
        },
        json={
            "description": "已补充巡检记录并加装防滑垫，后续每周复查。",
            "expected_version": detail["row_version"],
        },
        timeout=15,
    )
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "closed"
    assert response.json()["round"] == 1

    updated = get(platform, staff_a, f"/api/v1/unit/consultations/{consultation_id}").json()
    assert updated["status"] == "closed"
    assert updated["closed_at"] is not None
    assert updated["rectifications"][-1]["initiator"] == "unit"
    assert updated["rectifications"][-1]["description"] == "已补充巡检记录并加装防滑垫，后续每周复查。"
    assert any(event["event_type"] == "rectification" for event in updated["events"])

    unresolved = post(
        platform,
        student_one,
        f"/api/v1/consultations/{consultation_id}/rectifications",
        {"description": "现场仍有问题，需要再次处理。"},
    )
    assert unresolved.status_code == 201, unresolved.text
    assert unresolved.json()["status"] == "processing"


def test_supplement_request_and_withdraw_reply(
    platform: Platform, student_one: str, staff_a: str, directory_context: dict
) -> None:
    consultation_id = submitted_id(platform, student_one, directory_context)
    assert post(platform, staff_a, f"/api/v1/consultations/{consultation_id}/claim").status_code == 200

    supplement = post(
        platform,
        staff_a,
        f"/api/v1/consultations/{consultation_id}/supplement-request",
        {"content": "请补充具体教室门牌号。"},
    )
    assert supplement.status_code == 200
    detail = get(platform, student_one, f"/api/v1/me/consultations/{consultation_id}").json()
    assert detail["status"] == "processing"
    assert any(event["text"] == "请补充具体教室门牌号。" for event in detail["events"])

    replied = post(
        platform,
        staff_a,
        f"/api/v1/consultations/{consultation_id}/final-reply",
        {"content": "第一次答复：已报修。"},
    )
    assert replied.status_code == 200
    withdrawn = post(
        platform,
        staff_a,
        f"/api/v1/consultations/{consultation_id}/withdraw-reply",
        {"reason": "答复内容有误需更正"},
    )
    assert withdrawn.status_code == 200
    assert withdrawn.json()["status"] == "processing"
    body = get(
        platform, staff_a, f"/api/v1/unit/consultations/{consultation_id}"
    ).json()
    assert body["final_reply"] is None
    assert (
        post(
            platform,
            staff_a,
            f"/api/v1/consultations/{consultation_id}/withdraw-reply",
            {"reason": "没有可撤销的答复"},
        ).status_code
        == 409
    )


def test_transfer_rules(
    platform: Platform,
    student_one: str,
    staff_a: str,
    staff_a2: str,
    staff_b: str,
    directory_context: dict,
) -> None:
    consultation_id = submitted_id(platform, student_one, directory_context)
    assert post(platform, staff_a, f"/api/v1/consultations/{consultation_id}/claim").status_code == 200

    other_unit = post(
        platform,
        staff_a,
        f"/api/v1/consultations/{consultation_id}/transfer",
        {"target_user_id": 100_000_000 + 7, "reason": "目标经办人员不存在"},
    )
    assert other_unit.status_code == 404

    assert (
        post(
            platform,
            staff_b,
            f"/api/v1/consultations/{consultation_id}/transfer",
            {"target_user_id": 1, "reason": "非当前经办人不能转办"},
        ).status_code
        in (403, 404)
    )

    moved = post(
        platform,
        staff_a,
        f"/api/v1/consultations/{consultation_id}/transfer",
        {"target_user_id": _user_id(platform, staff_a2), "reason": "转给同事继续跟进"},
    )
    assert moved.status_code == 200, moved.text
    assert _unit_consultation(platform, staff_a2, consultation_id)["claimed"] is True


def _user_id(platform: Platform, token: str) -> int:
    response = get(platform, token, "/api/v1/auth/me")
    assert response.status_code == 200, response.text
    return response.json()["user_id"]


def _unit_consultation(platform: Platform, token: str, consultation_id: int) -> dict:
    response = get(platform, token, f"/api/v1/unit/consultations/{consultation_id}")
    assert response.status_code == 200, response.text
    return response.json()


def test_admin_assign_reassign_and_direct_operations(
    platform: Platform,
    admin: str,
    student_one: str,
    staff_a: str,
    staff_b: str,
    directory_context: dict,
) -> None:
    consultation_id = submitted_id(platform, student_one, directory_context)

    assert (
        post(
            platform,
            staff_a,
            f"/api/v1/admin/consultations/{consultation_id}/assign",
            {"target_user_id": _user_id(platform, staff_a), "reason": "普通工作人员不能分派"},
        ).status_code
        == 403
    )

    updated = post(
        platform,
        admin,
        f"/api/v1/admin/consultations/{consultation_id}/direct-update",
        {"content": "管理员补充了受影响范围说明。", "reason": "补全正文信息"},
    )
    assert updated.status_code == 200, updated.text

    assigned = post(
        platform,
        admin,
        f"/api/v1/admin/consultations/{consultation_id}/assign",
        {"target_user_id": _user_id(platform, staff_b), "reason": "按职责分派给乙单位"},
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["unit_id"] == directory_context["unit_b"]

    assert (
        post(
            platform,
            admin,
            f"/api/v1/admin/consultations/{consultation_id}/assign",
            {"target_user_id": _user_id(platform, staff_a), "reason": "已认领应走改派"},
        ).status_code
        == 409
    )

    reassigned = post(
        platform,
        admin,
        f"/api/v1/admin/consultations/{consultation_id}/reassign",
        {"target_user_id": _user_id(platform, staff_a), "reason": "改派回甲单位办理"},
    )
    assert reassigned.status_code == 200, reassigned.text
    assert reassigned.json()["unit_id"] == directory_context["unit_a"]

    assert (
        post(
            platform,
            admin,
            f"/api/v1/admin/consultations/{consultation_id}/direct-update",
            {"content": "已认领后管理员不能直接改正文。", "reason": "该咨询已被认领"},
        ).status_code
        == 409
    )

    assert (
        post(
            platform,
            admin,
            f"/api/v1/admin/consultations/{consultation_id}/void",
            {"reason": "重复提交"},
        ).status_code
        == 200
    )
    assert (
        get(platform, student_one, f"/api/v1/me/consultations/{consultation_id}").json()["status"]
        == "cancelled"
    )

    unclaimed = submitted_id(platform, student_one, directory_context)
    closed = post(
        platform,
        admin,
        f"/api/v1/admin/consultations/{unclaimed}/direct-close",
        {"reason": "情形已变化，由管理员直接关闭", "note": "该问题已由其他渠道解决。"},
    )
    assert closed.status_code == 200, closed.text
    assert closed.json()["status"] == "closed"

    listing = get(platform, admin, "/api/v1/admin/consultations?page_size=100")
    assert listing.status_code == 200
    assert any(item["id"] == unclaimed for item in listing.json()["items"])
    unclaimed_only = get(platform, admin, "/api/v1/admin/consultations?unclaimed=true&page_size=100")
    assert all(item["claimed"] is False for item in unclaimed_only.json()["items"])


def test_faq_nomination_and_listing(
    platform: Platform,
    admin: str,
    student_one: str,
    staff_a: str,
    staff_b: str,
    directory_context: dict,
) -> None:
    consultation_id = closed_public_consultation(platform, student_one, staff_a, directory_context)

    assert (
        post(
            platform,
            staff_b,
            "/api/v1/faq/nominations",
            {"consultation_id": consultation_id, "reason": "其他单位不能提名"},
        ).status_code
        == 404
    )

    nominated = post(
        platform,
        staff_a,
        "/api/v1/faq/nominations",
        {"consultation_id": consultation_id, "reason": "该问题重复出现，建议列为常见问题"},
    )
    assert nominated.status_code == 201, nominated.text
    nomination_id = nominated.json()["id"]

    assert (
        post(
            platform,
            staff_a,
            "/api/v1/faq/nominations",
            {"consultation_id": consultation_id, "reason": "重复的待审批申请"},
        ).status_code
        == 409
    )
    assert (
        post(
            platform,
            staff_a,
            f"/api/v1/faq/nominations/{nomination_id}",
            {"status": "approved", "decision_reason": "普通工作人员不能审批"},
        ).status_code
        in (403, 405)
    )

    approved = patch(
        platform,
        admin,
        f"/api/v1/faq/nominations/{nomination_id}",
        {"status": "approved", "decision_reason": "确认可复用为常见问题"},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"

    faq = get(platform, student_one, "/api/v1/faq?page_size=100")
    assert faq.status_code == 200
    assert any(item["id"] == consultation_id and item["faq"] is True for item in faq.json()["items"])

    tab = get(platform, student_one, "/api/v1/public/consultations?tab=faq&page_size=100")
    assert all(item["faq"] is True for item in tab.json()["items"])

    rejected_target = closed_public_consultation(platform, student_one, staff_a, directory_context)
    second = post(
        platform,
        staff_a,
        "/api/v1/faq/nominations",
        {"consultation_id": rejected_target, "reason": "这一条更像个案，试试驳回"},
    )
    assert second.status_code == 201
    rejected = patch(
        platform,
        admin,
        f"/api/v1/faq/nominations/{second.json()['id']}",
        {"status": "rejected", "decision_reason": "个案特征明显，不列为常见问题"},
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"


def test_privacy_redaction_and_visibility_change(
    platform: Platform,
    admin: str,
    student_one: str,
    staff_a: str,
    directory_context: dict,
) -> None:
    consultation_id = closed_public_consultation(platform, student_one, staff_a, directory_context)

    request = post(
        platform,
        student_one,
        "/api/v1/privacy-requests",
        {
            "consultation_id": consultation_id,
            "request_type": "redact",
            "reason": "正文里有宿舍号，希望公开版本打码",
        },
    )
    assert request.status_code == 201, request.text
    request_id = request.json()["id"]

    assert (
        post(
            platform,
            student_one,
            "/api/v1/privacy-requests",
            {
                "consultation_id": consultation_id,
                "request_type": "redact",
                "reason": "重复的待审批申请",
            },
        ).status_code
        == 409
    )

    missing_text = patch(
        platform,
        admin,
        f"/api/v1/privacy-requests/{request_id}",
        {"status": "approved", "decision_reason": "同意打码"},
    )
    assert missing_text.status_code == 422

    approved = patch(
        platform,
        admin,
        f"/api/v1/privacy-requests/{request_id}",
        {
            "status": "approved",
            "decision_reason": "同意打码后公开",
            "redacted_content": "教学楼的空调连续三天不制冷，希望后勤尽快检修（具体位置已隐去）。",
        },
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["publication_action"] == "replaced"

    public_body = get(platform, student_one, f"/api/v1/public/consultations/{consultation_id}").json()
    assert public_body["question"].startswith("教学楼的空调")
    assert "（具体位置已隐去）" in public_body["question"]
    assert public_body["redacted"] is True
    assert public_content_of(platform, consultation_id) == (
        "教学楼的空调连续三天不制冷，希望后勤尽快检修（具体位置已隐去）。"
    )

    staff_view = _unit_consultation(platform, staff_a, consultation_id)
    assert staff_view["content"].startswith("教学楼的空调")
    assert "隐去" not in staff_view["content"]
    assert staff_view["public_content"].endswith("（具体位置已隐去）。")

    kinds = [event["event_type"] for event in outbox_events(platform, consultation_id)]
    assert "consultation.publication.changed.v1" in kinds

    visibility_target = closed_public_consultation(
        platform, student_one, staff_a, directory_context
    )
    change = post(
        platform,
        staff_a,
        "/api/v1/privacy-requests",
        {
            "consultation_id": visibility_target,
            "request_type": "visibility_change",
            "reason": "涉及内部流程细节，建议改为受限",
        },
    )
    assert change.status_code == 201, change.text
    decided = patch(
        platform,
        admin,
        f"/api/v1/privacy-requests/{change.json()['id']}",
        {"status": "approved", "decision_reason": "同意转为受限可见"},
    )
    assert decided.status_code == 200
    assert decided.json()["publication_action"] == "retracted"
    assert (
        get(platform, student_one, f"/api/v1/public/consultations/{visibility_target}").status_code
        == 404
    )


def test_privacy_request_filter_requester_name_and_withdraw(
    platform: Platform,
    admin: str,
    student_one: str,
    student_two: str,
    staff_a: str,
    directory_context: dict,
) -> None:
    first = closed_public_consultation(platform, student_one, staff_a, directory_context)
    second = closed_public_consultation(platform, student_one, staff_a, directory_context)
    me = get(platform, student_one, "/api/v1/auth/me").json()
    requester_name = me["display_name"]

    first_request = post(
        platform,
        student_one,
        "/api/v1/privacy-requests",
        {
            "consultation_id": first,
            "request_type": "redact",
            "reason": "第一条咨询申请打码用于校验过滤与撤回",
        },
    )
    second_request = post(
        platform,
        student_one,
        "/api/v1/privacy-requests",
        {
            "consultation_id": second,
            "request_type": "visibility_change",
            "reason": "第二条咨询申请转受限用于校验按咨询过滤",
        },
    )
    assert first_request.status_code == 201, first_request.text
    assert second_request.status_code == 201, second_request.text
    assert first_request.json()["requester_name"] == requester_name
    first_id = first_request.json()["id"]

    filtered = get(
        platform,
        student_one,
        f"/api/v1/privacy-requests?consultation_id={first}&page_size=100",
    )
    assert filtered.status_code == 200, filtered.text
    filtered_body = filtered.json()
    assert filtered_body["total"] == 1
    assert {item["id"] for item in filtered_body["items"]} == {first_id}
    assert filtered_body["items"][0]["requester_name"] == requester_name

    admin_filtered = get(
        platform,
        admin,
        f"/api/v1/privacy-requests?consultation_id={second}&page_size=100",
    )
    assert admin_filtered.status_code == 200, admin_filtered.text
    assert admin_filtered.json()["total"] == 1
    assert admin_filtered.json()["items"][0]["consultation_id"] == second
    assert admin_filtered.json()["items"][0]["requester_name"] == requester_name

    # 其他学生看不到且不能撤回别人的申请。
    other_view = get(
        platform,
        student_two,
        f"/api/v1/privacy-requests?consultation_id={first}&page_size=100",
    )
    assert other_view.json()["total"] == 0
    other_withdraw = post(
        platform, student_two, f"/api/v1/privacy-requests/{first_id}/withdraw"
    )
    assert other_withdraw.status_code == 404

    withdrawn = post(
        platform, student_one, f"/api/v1/privacy-requests/{first_id}/withdraw"
    )
    assert withdrawn.status_code == 200, withdrawn.text
    assert withdrawn.json()["status"] == "withdrawn"
    assert withdrawn.json()["decided_by"] is None
    assert withdrawn.json()["decision_reason"] == "申请人主动撤回申请"
    assert withdrawn.json()["requester_name"] == requester_name

    repeat = post(
        platform, student_one, f"/api/v1/privacy-requests/{first_id}/withdraw"
    )
    assert repeat.status_code == 409

    admin_withdrawn = get(
        platform, admin, "/api/v1/privacy-requests?status=withdrawn&page_size=100"
    ).json()["items"]
    assert any(item["id"] == first_id for item in admin_withdrawn)

    # 撤回后释放入口，可以重新提交同一咨询的申请。
    resubmitted = post(
        platform,
        student_one,
        "/api/v1/privacy-requests",
        {
            "consultation_id": first,
            "request_type": "redact",
            "reason": "撤回后重新提交打码申请",
        },
    )
    assert resubmitted.status_code == 201, resubmitted.text


def test_privacy_redaction_preview_and_sync_progress_final_reply(
    platform: Platform,
    admin: str,
    student_one: str,
    staff_a: str,
    directory_context: dict,
) -> None:
    phone = "13912345678"
    consultation_id = submitted_id(
        platform,
        student_one,
        directory_context,
        visibility="public",
        content=f"公开正文：宿舍空调故障，联系电话 {phone}，请尽快处理。",
    )
    assert post(platform, staff_a, f"/api/v1/consultations/{consultation_id}/claim").status_code == 200
    progress = post(
        platform,
        staff_a,
        f"/api/v1/consultations/{consultation_id}/progress",
        {"content": f"阶段进展：已联系学生，电话 {phone}。"},
    )
    assert progress.status_code == 200, progress.text
    reply = post(
        platform,
        staff_a,
        f"/api/v1/consultations/{consultation_id}/final-reply",
        {"content": f"最终答复：已处理完成，联系电话 {phone}。"},
    )
    assert reply.status_code == 200, reply.text

    request = post(
        platform,
        student_one,
        "/api/v1/privacy-requests",
        {
            "consultation_id": consultation_id,
            "request_type": "redact",
            "reason": "公开进展与最终答复仍包含联系电话",
        },
    )
    assert request.status_code == 201, request.text
    request_id = request.json()["id"]

    preview_url = f"/api/v1/admin/privacy-requests/{request_id}/redaction-preview"
    assert get(platform, student_one, preview_url).status_code == 403
    preview = get(platform, admin, preview_url)
    assert preview.status_code == 200, preview.text
    preview_body = preview.json()
    assert phone not in preview_body["public_content"]["suggested"]
    assert len(preview_body["progress_events"]) == 1
    progress_event_id = preview_body["progress_events"][0]["event_id"]
    assert phone not in preview_body["progress_events"][0]["suggested"]
    assert preview_body["final_reply"] is not None
    assert phone not in preview_body["final_reply"]["suggested"]

    redacted_content = "公开正文：宿舍设施已检修（联系方式已隐去）。"
    redacted_progress = "阶段进展：已联系学生并确认上门时间。"
    redacted_reply = "最终答复：已处理完成，联系方式已隐去。"
    approved = patch(
        platform,
        admin,
        f"/api/v1/privacy-requests/{request_id}",
        {
            "status": "approved",
            "decision_reason": "同意同步遮挡公开正文、阶段进展与最终答复",
            "redacted_content": redacted_content,
            "redacted_progress": {str(progress_event_id): redacted_progress},
            "redacted_final_reply": redacted_reply,
        },
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["publication_action"] == "replaced"

    public_body = get(
        platform, student_one, f"/api/v1/public/consultations/{consultation_id}"
    ).json()
    assert public_body["question"] == redacted_content
    assert public_body["answer"] == redacted_reply
    progress_texts = [
        event["text"] for event in public_body["events"] if event["event_type"] == "progress"
    ]
    assert redacted_progress in progress_texts
    public_text = jsonlib.dumps(public_body, ensure_ascii=False)
    assert phone not in public_text
    assert public_body["redacted"] is True

    staff_view = _unit_consultation(platform, staff_a, consultation_id)
    assert phone in staff_view["content"]
    staff_progress = [
        event for event in staff_view["events"] if event["event_type"] == "progress"
    ]
    assert any(phone in (event["body"] or "") for event in staff_progress)
    assert any(event["public_body"] == redacted_progress for event in staff_progress)

    privacy_events = [
        event
        for event in outbox_events(platform, consultation_id)
        if event["event_type"] == "consultation.privacy_decided.v1"
    ]
    assert privacy_events
    payload = privacy_events[-1]["payload"]
    assert payload["request_id"] == request_id
    assert payload["decision_status"] == "approved"
    assert payload["requester_id"] == get(platform, student_one, "/api/v1/auth/me").json()["user_id"]
    assert phone not in jsonlib.dumps(payload, ensure_ascii=False)

    # 未显式提供进展／最终答复时，后端按敏感模式自动遮挡公开文本。
    auto_id = submitted_id(
        platform, student_one, directory_context, visibility="public"
    )
    assert post(platform, staff_a, f"/api/v1/consultations/{auto_id}/claim").status_code == 200
    assert (
        post(
            platform,
            staff_a,
            f"/api/v1/consultations/{auto_id}/progress",
            {"content": f"自动遮挡进展：电话 {phone}。"},
        ).status_code
        == 200
    )
    assert (
        post(
            platform,
            staff_a,
            f"/api/v1/consultations/{auto_id}/final-reply",
            {"content": f"自动遮挡最终答复：电话 {phone}。"},
        ).status_code
        == 200
    )
    auto_request = post(
        platform,
        student_one,
        "/api/v1/privacy-requests",
        {
            "consultation_id": auto_id,
            "request_type": "redact",
            "reason": "验证未提供进展和答复文本时自动遮挡",
        },
    )
    assert auto_request.status_code == 201, auto_request.text
    auto_approved = patch(
        platform,
        admin,
        f"/api/v1/privacy-requests/{auto_request.json()['id']}",
        {
            "status": "approved",
            "decision_reason": "同意自动遮挡全部公开敏感文字",
            "redacted_content": "自动遮挡后的公开正文。",
        },
    )
    assert auto_approved.status_code == 200, auto_approved.text
    auto_public = get(
        platform, student_one, f"/api/v1/public/consultations/{auto_id}"
    ).json()
    assert phone not in jsonlib.dumps(auto_public, ensure_ascii=False)


def test_internal_projection_only_for_public_closed(
    platform: Platform, student_one: str, staff_a: str, directory_context: dict
) -> None:
    url = f"{platform.url('consultation')}/internal/consultations"

    processing = submitted_id(platform, student_one, directory_context)
    assert post(platform, staff_a, f"/api/v1/consultations/{processing}/claim").status_code == 200
    assert httpx.get(f"{url}/{processing}/public-projection", headers=INTERNAL, timeout=15).status_code == 404

    public_closed = closed_public_consultation(platform, student_one, staff_a, directory_context)
    ok = httpx.get(f"{url}/{public_closed}/public-projection", headers=INTERNAL, timeout=15)
    assert ok.status_code == 200, ok.text
    body = ok.json()
    assert body["answer"].startswith("已安排维修")
    text = jsonlib.dumps(body, ensure_ascii=False)
    assert "phone" not in text and "20260001" not in text

    assert httpx.get(f"{url}/{public_closed}/public-projection", timeout=15).status_code == 401

    restricted = submitted_id(platform, student_one, directory_context, visibility="restricted")
    assert post(platform, staff_a, f"/api/v1/consultations/{restricted}/claim").status_code == 200
    assert (
        post(
            platform,
            staff_a,
            f"/api/v1/consultations/{restricted}/final-reply",
            {"content": "受限咨询不进入 AI 索引。"},
        ).status_code
        == 200
    )
    assert httpx.get(f"{url}/{restricted}/public-projection", headers=INTERNAL, timeout=15).status_code == 404


def test_unauthenticated_and_role_guards(
    platform: Platform, student_one: str, staff_a: str, directory_context: dict
) -> None:
    consultation_id = submitted_id(platform, student_one, directory_context)

    assert httpx.get(f"{platform.gateway_url}/api/v1/me/consultations", timeout=15).status_code == 401
    assert (
        httpx.post(
            f"{platform.gateway_url}/api/v1/consultations/{consultation_id}/claim", timeout=15
        ).status_code
        == 401
    )
    assert (
        post(platform, student_one, f"/api/v1/consultations/{consultation_id}/claim").status_code
        == 403
    )
    assert (
        post(
            platform,
            staff_a,
            "/api/v1/consultations",
            {
                "type": "consultation",
                "topic_id": directory_context["topic"],
                "unit_id": directory_context["unit_a"],
                "content": "经办人员不能以学生身份提交咨询。",
                "visibility": "restricted",
                "confirm_visibility": True,
            },
        ).status_code
        == 403
    )
    assert get(platform, student_one, "/api/v1/unit/consultations?page_size=10").status_code == 403
    assert get(platform, staff_a, "/api/v1/admin/consultations?page_size=10").status_code == 403
    assert (
        httpx.get(f"{platform.gateway_url}/internal/consultations/1/public-projection", timeout=15).status_code
        == 404
    )


def test_pagination_contract(platform: Platform, student_one: str) -> None:
    ok = get(platform, student_one, "/api/v1/me/consultations?page=1&page_size=2")
    assert ok.status_code == 200
    body = ok.json()
    assert set(body) >= {"items", "page", "page_size", "total"}
    assert body["page"] == 1 and body["page_size"] == 2 and len(body["items"]) <= 2

    too_large = get(platform, student_one, "/api/v1/me/consultations?page_size=101")
    assert too_large.status_code == 422
    assert "field_errors" in too_large.json()

    bad_status = get(platform, student_one, "/api/v1/me/consultations?status=bogus")
    assert bad_status.status_code == 422


def test_seeded_staff_accounts_can_open_their_unit_workbench(platform: Platform) -> None:
    """幂等种子账号必须已归属单位，登录后能进入本单位工作台而不是被告知“不是经办人员”。"""

    unit_ids: set[int] = set()
    for username in ("staff01", "staff02", "staff03"):
        token = login(platform, username)
        me = get(platform, token, "/api/v1/auth/me")
        assert me.status_code == 200, me.text
        assert me.json()["role"] == "staff"
        assert me.json()["unit_id"] is not None, f"{username} 未归属单位"
        unit_ids.add(me.json()["unit_id"])
        workbench = get(platform, token, "/api/v1/unit/consultations?page_size=20")
        assert workbench.status_code == 200, workbench.text
        assert "items" in workbench.json()
    assert len(unit_ids) == 3, "三个预置经办人员应分属三个不同的单位"


def test_staff_without_unit_gets_specific_workbench_error(
    platform: Platform, admin: str
) -> None:
    username = f"it-staff-nounit-{uuid.uuid4().hex[:8]}"
    created = post(
        platform,
        admin,
        "/api/v1/admin/users",
        {
            "username": username,
            "password": STAFF_PASSWORD,
            "display_name": "未分配单位的经办人员",
            "role": "staff",
            "identity_category": "工作人员",
            "reason": "集成测试创建未分配单位的经办人员",
        },
    )
    assert created.status_code == 201, created.text

    token = login(platform, username, STAFF_PASSWORD)
    response = get(platform, token, "/api/v1/unit/consultations?page_size=20")
    assert response.status_code == 403, response.text
    assert response.json()["code"] == "FORBIDDEN"
    assert "尚未分配单位" in response.json()["message"]


def test_identity_visible_to_students_default_and_opt_in_public_detail(
    platform: Platform,
    student_one: str,
    student_two: str,
    staff_a: str,
    directory_context: dict,
) -> None:
    """FR-05／BR-06／SC-03 场景 5：默认匿名，实名时公开详情仅显示姓名。"""

    # 默认：不传 identity_visible_to_students 时对其他学生隐藏身份。
    default_id = closed_public_consultation(platform, student_one, staff_a, directory_context)
    owner_default = get(platform, student_one, f"/api/v1/me/consultations/{default_id}")
    assert owner_default.status_code == 200
    assert owner_default.json()["identity_visible_to_students"] is False
    anonymous = get(platform, student_two, f"/api/v1/public/consultations/{default_id}")
    assert anonymous.status_code == 200, anonymous.text
    assert anonymous.json()["author_name"] is None
    anonymous_text = jsonlib.dumps(anonymous.json(), ensure_ascii=False)
    for secret in ("学生一号", "20260001", "13900000001", "本科生"):
        assert secret not in anonymous_text

    # 对部门匿名 + 对其他学生实名显示姓名：两个选项独立组合，仍不泄露学号／电话／学院。
    named_id = closed_public_consultation(
        platform,
        student_one,
        staff_a,
        directory_context,
        identity_visible_to_unit=False,
        identity_visible_to_students=True,
        phone_included=True,
    )
    owner_named = get(platform, student_one, f"/api/v1/me/consultations/{named_id}").json()
    assert owner_named["identity_visible_to_unit"] is False
    assert owner_named["identity_visible_to_students"] is True

    staff_detail = get(platform, staff_a, f"/api/v1/unit/consultations/{named_id}").json()
    assert staff_detail["student"] is None
    assert staff_detail["phone"] is None
    assert get(platform, staff_a, f"/api/v1/consultations/{named_id}/phone").status_code == 403

    named = get(platform, student_two, f"/api/v1/public/consultations/{named_id}")
    assert named.status_code == 200, named.text
    body = named.json()
    assert body["author_name"] == "学生一号"
    for forbidden_key in ("student", "student_no", "phone", "identity_category", "author_unit_name"):
        assert forbidden_key not in body
    named_text = jsonlib.dumps(body, ensure_ascii=False)
    for secret in ("20260001", "13900000001", "本科生"):
        assert secret not in named_text

    listing = get(platform, student_two, "/api/v1/public/consultations?page_size=100")
    assert listing.status_code == 200
    items = {item["id"]: item for item in listing.json()["items"]}
    assert items[default_id]["author_name"] is None
    assert items[named_id]["author_name"] == "学生一号"
    assert "20260001" not in jsonlib.dumps(items[named_id], ensure_ascii=False)

    # AI 公开投影契约不引入姓名。
    internal_url = f"{platform.url('consultation')}/internal/consultations"
    projection = httpx.get(
        f"{internal_url}/{named_id}/public-projection", headers=INTERNAL, timeout=15
    )
    assert projection.status_code == 200, projection.text
    assert "author_name" not in projection.json()
    assert "学生一号" not in jsonlib.dumps(projection.json(), ensure_ascii=False)
    projections = httpx.get(
        f"{internal_url}/public-projections", headers=INTERNAL, timeout=15
    )
    assert projections.status_code == 200, projections.text
    assert all("author_name" not in row for row in projections.json())


def test_identity_visible_to_students_immutable_for_student_and_admin_direct_update(
    platform: Platform,
    student_one: str,
    student_two: str,
    staff_a: str,
    admin: str,
    directory_context: dict,
) -> None:
    """FR-05／BR-06：提交后学生不能自行变更实名选项，非本人不可修改，管理员带原因可调整。"""

    consultation_id = submitted_id(
        platform,
        student_one,
        directory_context,
        visibility="public",
        identity_visible_to_students=True,
        identity_visible_to_unit=True,
    )
    # 非本人修改选项被拒绝。
    assert (
        patch(
            platform,
            student_two,
            f"/api/v1/consultations/{consultation_id}",
            {"identity_visible_to_students": False},
        ).status_code
        == 404
    )
    # 学生本人提交后不能自行变更。
    denied = patch(
        platform,
        student_one,
        f"/api/v1/consultations/{consultation_id}",
        {"identity_visible_to_students": False},
    )
    assert denied.status_code == 422, denied.text
    assert "identity_visible_to_students" in denied.json().get("field_errors", {})
    # 与原值一致时不算变更，允许正常编辑正文。
    same = patch(
        platform,
        student_one,
        f"/api/v1/consultations/{consultation_id}",
        {"content": "补充说明：空调外机也有异响。", "identity_visible_to_students": True},
    )
    assert same.status_code == 200, same.text
    assert same.json()["identity_visible_to_students"] is True
    # extra="forbid" 保持不变。
    forbidden = submit(
        platform, student_one, directory_context, author_name="伪造姓名"
    )
    assert forbidden.status_code == 422
    assert "author_name" in forbidden.json().get("field_errors", {})

    # 管理员带原因直接更新可以调整该选项。
    updated = post(
        platform,
        admin,
        f"/api/v1/admin/consultations/{consultation_id}/direct-update",
        {"identity_visible_to_students": False, "reason": "学生申请撤回实名显示姓名"},
    )
    assert updated.status_code == 200, updated.text
    assert get(platform, student_one, f"/api/v1/me/consultations/{consultation_id}").json()[
        "identity_visible_to_students"
    ] is False

    assert post(platform, staff_a, f"/api/v1/consultations/{consultation_id}/claim").status_code == 200
    assert (
        post(
            platform,
            staff_a,
            f"/api/v1/consultations/{consultation_id}/final-reply",
            {"content": "已安排检修，空调恢复制冷。"},
        ).status_code
        == 200
    )
    public_detail = get(
        platform, student_two, f"/api/v1/public/consultations/{consultation_id}"
    ).json()
    assert public_detail["author_name"] is None
