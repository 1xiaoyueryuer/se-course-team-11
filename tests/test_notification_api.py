"""F05 FR-14／FR-15：超时扫描、自动督办、outbox 通知与消息中心集成测试。

真实 PostgreSQL＋七个 uvicorn 进程；经网关调用对外业务 API，内部接口与 worker 直连服务。
测试冻结 worker 的 ``at``，同时在夹具中关闭后台线程，避免与断言产生竞态。
"""

from __future__ import annotations

import json as jsonlib
import uuid
from datetime import date, datetime, time, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
import sqlalchemy as sa
from sqlalchemy.orm import sessionmaker

from conftest import Platform, ensure_topic_unit
from notification_service.worker import run_cycle
from se_course_common.errors import AppError, ErrorCode

INTERNAL = {"X-Internal-Token": "integration-test-internal-token"}
BEIJING = timezone(timedelta(hours=8))
ACCOUNT_PASSWORD = "it-f05-account-password"
FUTURE = datetime(2031, 1, 15, 4, 0, tzinfo=timezone.utc)
CONTENT = "教学楼的空调连续三天不制冷，希望后勤尽快检修。"


def login(platform: Platform, username: str, password: str | None = None) -> str:
    response = httpx.post(
        f"{platform.gateway_url}/api/v1/auth/login",
        json={
            "username": username,
            "password": password or platform.seed_demo_password,
        },
        timeout=15,
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def get(
    platform: Platform,
    token: str,
    path: str,
    *,
    params: dict | None = None,
) -> httpx.Response:
    return httpx.get(
        f"{platform.gateway_url}{path}", headers=auth(token), params=params, timeout=20
    )


def post(
    platform: Platform, token: str, path: str, payload: dict | None = None
) -> httpx.Response:
    return httpx.post(
        f"{platform.gateway_url}{path}",
        headers=auth(token),
        json=payload if payload is not None else {},
        timeout=20,
    )


@pytest.fixture(scope="module")
def admin(platform: Platform) -> str:
    return login(platform, platform.seed_admin, platform.seed_admin_password)


@pytest.fixture(scope="module")
def admin_id(platform: Platform, admin: str) -> int:
    response = get(platform, admin, "/api/v1/auth/me")
    assert response.status_code == 200, response.text
    return int(response.json()["user_id"])


@pytest.fixture(scope="module")
def context(platform: Platform, admin: str) -> dict[str, int]:
    units = get(platform, admin, "/api/v1/units", params={"page_size": 100})
    topics = get(platform, admin, "/api/v1/topics", params={"page_size": 100})
    assert units.status_code == 200 and topics.status_code == 200
    active_units = [row for row in units.json()["items"] if row["is_active"]]
    assert active_units and topics.json()["items"]
    context = {"unit_id": int(active_units[0]["id"]), "topic_id": int(topics.json()["items"][0]["id"])}
    ensure_topic_unit(
        platform, admin, topic_id=context["topic_id"], unit_id=context["unit_id"]
    )
    return context


def _create_account(
    platform: Platform,
    admin_token: str,
    *,
    role: str,
    unit_id: int | None = None,
) -> dict:
    username = f"it-f05-{role}-{uuid.uuid4().hex[:10]}"
    payload: dict = {
        "username": username,
        "password": ACCOUNT_PASSWORD,
        "display_name": f"F05测试{role}",
        "role": role,
        "reason": "F05 集成测试创建隔离账号",
    }
    if role == "student":
        payload["student_no"] = f"ITF05{uuid.uuid4().hex[:8]}"
        payload["identity_category"] = "本科生"
    if role == "staff":
        payload["unit_id"] = unit_id
        payload["identity_category"] = "工作人员"
    response = post(platform, admin_token, "/api/v1/admin/users", payload)
    assert response.status_code == 201, response.text
    user_id = int(response.json()["user_id"])
    token = login(platform, username, ACCOUNT_PASSWORD)
    return {"user_id": user_id, "username": username, "token": token}


def new_student(platform: Platform, admin_token: str) -> dict:
    return _create_account(platform, admin_token, role="student")


def new_staff(platform: Platform, admin_token: str, unit_id: int) -> dict:
    return _create_account(platform, admin_token, role="staff", unit_id=unit_id)


def submit_and_claim(
    platform: Platform,
    *,
    student_token: str,
    staff_token: str,
    context: dict[str, int],
    content: str = CONTENT,
) -> int:
    created = post(
        platform,
        student_token,
        "/api/v1/consultations",
        {
            "type": "consultation",
            "topic_id": context["topic_id"],
            "unit_id": context["unit_id"],
            "content": content,
            "visibility": "restricted",
            "identity_visible_to_unit": True,
            "phone_included": False,
            "image_ids": [],
            "confirm_visibility": True,
        },
    )
    assert created.status_code == 201, created.text
    consultation_id = int(created.json()["consultation_id"])
    claimed = post(platform, staff_token, f"/api/v1/consultations/{consultation_id}/claim")
    assert claimed.status_code == 200, claimed.text
    assert claimed.json()["status"] == "processing"
    return consultation_id


def unit_detail(platform: Platform, staff_token: str, consultation_id: int) -> dict:
    response = get(platform, staff_token, f"/api/v1/unit/consultations/{consultation_id}")
    assert response.status_code == 200, response.text
    return response.json()


def run_worker(platform: Platform, at: datetime) -> dict:
    response = httpx.post(
        f"{platform.url('notification')}/internal/workers/run",
        params={"at": at.isoformat()},
        headers=INTERNAL,
        timeout=90,
    )
    assert response.status_code == 200, response.text
    return response.json()


def due_ids(platform: Platform, at: datetime, *, rule_version: int | None = None) -> set[int]:
    params: dict = {"at": at.isoformat(), "limit": 500}
    if rule_version is not None:
        params["rule_version"] = rule_version
    response = httpx.get(
        f"{platform.url('consultation')}/internal/consultations/due",
        params=params,
        headers=INTERNAL,
        timeout=20,
    )
    assert response.status_code == 200, response.text
    return {int(item["consultation_id"]) for item in response.json()["items"]}


def all_messages(platform: Platform, token: str, **params) -> list[dict]:
    items: list[dict] = []
    page = 1
    while True:
        response = get(
            platform,
            token,
            "/api/v1/messages",
            params={**params, "page": page, "page_size": 100},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        items.extend(body["items"])
        if len(items) >= body["total"]:
            return items
        page += 1


def next_day_at(due_at: str, *, delay_seconds: int = 5) -> datetime:
    day = date.fromisoformat(due_at) + timedelta(days=1)
    return datetime.combine(day, time(0, 0), tzinfo=BEIJING) + timedelta(
        seconds=delay_seconds
    )


def _engine(platform: Platform, domain: str):
    return sa.create_engine(platform.role_url(domain))


def consultation_row(platform: Platform, consultation_id: int) -> dict:
    engine = _engine(platform, "consultation")
    try:
        with engine.connect() as connection:
            row = connection.execute(
                sa.text(
                    "SELECT status, stage_no, stage_rule_version, stage_due_at, "
                    "first_reply_at FROM consultations WHERE id = :id"
                ),
                {"id": consultation_id},
            ).one()
    finally:
        engine.dispose()
    return {
        "status": row[0],
        "stage_no": row[1],
        "stage_rule_version": row[2],
        "stage_due_at": row[3],
        "first_reply_at": row[4],
    }


def supervision_rows(platform: Platform, consultation_id: int) -> list[dict]:
    engine = _engine(platform, "consultation")
    try:
        with engine.connect() as connection:
            rows = connection.execute(
                sa.text(
                    "SELECT id, rule_version, stage_no, status, dedup_key, due_at "
                    "FROM supervisions WHERE consultation_id = :id ORDER BY id"
                ),
                {"id": consultation_id},
            ).all()
    finally:
        engine.dispose()
    return [
        {
            "id": row[0],
            "rule_version": row[1],
            "stage_no": row[2],
            "status": row[3],
            "dedup_key": row[4],
            "due_at": row[5],
        }
        for row in rows
    ]


def test_timeout_turns_supervising_and_notifies_handler_and_admins(
    platform: Platform,
    admin: str,
    context: dict[str, int],
) -> None:
    student = new_student(platform, admin)
    staff = new_staff(platform, admin, context["unit_id"])
    consultation_id = submit_and_claim(
        platform,
        student_token=student["token"],
        staff_token=staff["token"],
        context=context,
    )
    detail = unit_detail(platform, staff["token"], consultation_id)
    due_at = detail["stage_due_at"]
    assert due_at is not None

    due_day_end = datetime.combine(
        date.fromisoformat(due_at), time(23, 59, 59), tzinfo=BEIJING
    )
    overdue_at = next_day_at(due_at)
    assert consultation_id not in due_ids(platform, due_day_end)
    assert consultation_id in due_ids(platform, overdue_at)

    first_run = run_worker(platform, overdue_at)
    assert first_run["due_count"] >= 1

    assert unit_detail(platform, staff["token"], consultation_id)["status"] == "supervising"
    student_detail = get(
        platform, student["token"], f"/api/v1/me/consultations/{consultation_id}"
    ).json()
    assert student_detail["status"] == "processing"
    assert student_detail["student_status"] == "processing"
    assert student_detail["stage_due_at"] is None
    assert "supervising" not in jsonlib.dumps(student_detail, ensure_ascii=False)
    student_list = get(
        platform, student["token"], "/api/v1/me/consultations", params={"page_size": 100}
    ).json()["items"]
    listed = next(row for row in student_list if row["id"] == consultation_id)
    assert listed["status"] == "processing"
    assert listed["student_status"] == "processing"
    processing_filter = get(
        platform,
        student["token"],
        "/api/v1/me/consultations",
        params={"status": "processing", "page_size": 100},
    ).json()
    assert consultation_id in {row["id"] for row in processing_filter["items"]}
    hidden_filter = get(
        platform,
        student["token"],
        "/api/v1/me/consultations",
        params={"status": "supervising"},
    )
    assert hidden_filter.status_code == 422
    assert "status" in hidden_filter.json()["field_errors"]

    rows = supervision_rows(platform, consultation_id)
    assert len(rows) == 1
    assert rows[0]["status"] == "open"
    assert rows[0]["rule_version"] == consultation_row(platform, consultation_id)[
        "stage_rule_version"
    ]

    staff_messages = [
        message
        for message in all_messages(
            platform, staff["token"], type="supervision_timeout"
        )
        if message["consultation_id"] == consultation_id
    ]
    admin_messages = [
        message
        for message in all_messages(
            platform, admin, type="supervision_timeout"
        )
        if message["consultation_id"] == consultation_id
    ]
    assert len(staff_messages) == 1
    assert len(admin_messages) == 1
    assert staff_messages[0]["title"] == "阶段超时督办"
    assert admin_messages[0]["title"] == "出现超时督办"
    for message in [*staff_messages, *admin_messages]:
        assert message["is_read"] is False
        assert message["body"]
        assert "空调" not in message["body"]
        assert "13900000001" not in message["body"]
    assert all_messages(platform, student["token"]) == []

    # 重复扫描／重复触发：同一 consultation_id + rule_version + stage_no 只有一份督办和一份消息。
    second_run = run_worker(platform, overdue_at)
    assert "new_task_count" in second_run
    assert len(supervision_rows(platform, consultation_id)) == 1
    assert (
        len(
            [
                message
                for message in all_messages(
                    platform, staff["token"], type="supervision_timeout"
                )
                if message["consultation_id"] == consultation_id
            ]
        )
        == 1
    )
    assert (
        len(
            [
                message
                for message in all_messages(
                    platform, admin, type="supervision_timeout"
                )
                if message["consultation_id"] == consultation_id
            ]
        )
        == 1
    )


def test_progress_resets_stage_second_timeout_and_final_reply_notifies_student(
    platform: Platform,
    admin: str,
    context: dict[str, int],
) -> None:
    student = new_student(platform, admin)
    staff = new_staff(platform, admin, context["unit_id"])
    consultation_id = submit_and_claim(
        platform,
        student_token=student["token"],
        staff_token=staff["token"],
        context=context,
    )
    initial_stage = consultation_row(platform, consultation_id)
    rule_version = initial_stage["stage_rule_version"]
    assert rule_version is not None and rule_version >= 1
    first_due = unit_detail(platform, staff["token"], consultation_id)["stage_due_at"]
    run_worker(platform, next_day_at(first_due))
    assert unit_detail(platform, staff["token"], consultation_id)["status"] == "supervising"

    progressed = post(
        platform,
        staff["token"],
        f"/api/v1/consultations/{consultation_id}/progress",
        {"content": "已联系维修班组，预计次日上门处理。"},
    )
    assert progressed.status_code == 200, progressed.text
    assert progressed.json()["status"] == "processing"
    after_progress = consultation_row(platform, consultation_id)
    assert after_progress["first_reply_at"] is not None
    assert after_progress["stage_no"] == 2
    assert after_progress["stage_rule_version"] == rule_version
    assert after_progress["stage_due_at"] is not None
    assert supervision_rows(platform, consultation_id)[0]["status"] == "resolved"

    second_due = unit_detail(platform, staff["token"], consultation_id)["stage_due_at"]
    run_worker(platform, next_day_at(second_due))
    assert unit_detail(platform, staff["token"], consultation_id)["status"] == "supervising"
    rows = supervision_rows(platform, consultation_id)
    assert len(rows) == 2
    assert {row["stage_no"] for row in rows} == {1, 2}
    assert [row["status"] for row in rows] == ["resolved", "open"]
    assert (
        len(
            [
                message
                for message in all_messages(
                    platform, staff["token"], type="supervision_timeout"
                )
                if message["consultation_id"] == consultation_id
            ]
        )
        == 2
    )
    assert all_messages(platform, student["token"], type="supervision_timeout") == []

    final = post(
        platform,
        staff["token"],
        f"/api/v1/consultations/{consultation_id}/final-reply",
        {"content": "空调已完成检修并更换电容，运行恢复正常。"},
    )
    assert final.status_code == 200, final.text
    assert final.json()["status"] == "closed"
    assert consultation_row(platform, consultation_id)["first_reply_at"] == after_progress[
        "first_reply_at"
    ]

    run_worker(platform, next_day_at(second_due, delay_seconds=10))
    closings = [
        message
        for message in all_messages(
            platform, student["token"], type="consultation_closed"
        )
        if message["consultation_id"] == consultation_id
    ]
    assert len(closings) == 1
    assert closings[0]["title"] == "咨询已办结"
    assert "空调" not in closings[0]["body"]
    assert "13900000001" not in closings[0]["body"]

    run_worker(platform, next_day_at(second_due, delay_seconds=20))
    closings = [
        message
        for message in all_messages(
            platform, student["token"], type="consultation_closed"
        )
        if message["consultation_id"] == consultation_id
    ]
    assert len(closings) == 1
    student_detail = get(
        platform, student["token"], f"/api/v1/me/consultations/{consultation_id}"
    ).json()
    assert student_detail["status"] == "closed"
    assert student_detail["student_status"] == "closed"
    assert "supervising" not in jsonlib.dumps(student_detail, ensure_ascii=False)
    assert consultation_id not in due_ids(
        platform, next_day_at(second_due), rule_version=rule_version
    )


def test_message_center_permissions_filters_pagination_and_mark_read(
    platform: Platform,
    admin: str,
    context: dict[str, int],
) -> None:
    student = new_student(platform, admin)
    other_student = new_student(platform, admin)
    staff = new_staff(platform, admin, context["unit_id"])
    consultation_ids: list[int] = []
    for content in (
        "教学楼空调连续三天不制冷，希望尽快安排检修。",
        "宿舍楼热水供应时断时续，希望后勤排查管道。",
    ):
        consultation_id = submit_and_claim(
            platform,
            student_token=student["token"],
            staff_token=staff["token"],
            context=context,
            content=content,
        )
        final = post(
            platform,
            staff["token"],
            f"/api/v1/consultations/{consultation_id}/final-reply",
            {"content": "已安排检修并确认恢复正常运行。"},
        )
        assert final.status_code == 200, final.text
        consultation_ids.append(consultation_id)

    run_worker(platform, FUTURE)
    messages = all_messages(platform, student["token"], type="consultation_closed")
    relevant = [
        message
        for message in messages
        if message["consultation_id"] in consultation_ids
    ]
    assert len(relevant) == 2
    for message in relevant:
        assert message["type"] == "consultation_closed"
        assert "空调" not in message["body"]
        assert "热水" not in message["body"]
        assert "20260001" not in message["body"]

    first_page = get(
        platform,
        student["token"],
        "/api/v1/messages",
        params={"page": 1, "page_size": 1, "type": "consultation_closed"},
    )
    assert first_page.status_code == 200
    page_one = first_page.json()
    assert page_one["page"] == 1 and page_one["page_size"] == 1
    assert page_one["total"] == 2 and len(page_one["items"]) == 1
    second_page = get(
        platform,
        student["token"],
        "/api/v1/messages",
        params={"page": 2, "page_size": 1, "type": "consultation_closed"},
    ).json()
    assert len(second_page["items"]) == 1
    assert second_page["items"][0]["id"] != page_one["items"][0]["id"]

    invalid_type = get(
        platform, student["token"], "/api/v1/messages", params={"type": "bogus"}
    )
    assert invalid_type.status_code == 422
    assert "type" in invalid_type.json()["field_errors"]
    bad_page_size = get(
        platform, student["token"], "/api/v1/messages", params={"page_size": 101}
    )
    assert bad_page_size.status_code == 422

    unread = get(platform, student["token"], "/api/v1/messages/unread-count")
    assert unread.status_code == 200
    assert unread.json()["count"] == 2

    target = page_one["items"][0]
    marked = post(platform, student["token"], f"/api/v1/messages/{target['id']}/read", {})
    assert marked.status_code == 200, marked.text
    assert marked.json()["is_read"] is True
    first_read_at = marked.json()["read_at"]
    marked_again = post(
        platform, student["token"], f"/api/v1/messages/{target['id']}/read", {}
    )
    assert marked_again.status_code == 200
    assert marked_again.json()["read_at"] == first_read_at
    assert get(platform, student["token"], "/api/v1/messages/unread-count").json()[
        "count"
    ] == 1

    only_unread = get(
        platform,
        student["token"],
        "/api/v1/messages",
        params={"unread": True, "page_size": 100},
    ).json()
    only_read = get(
        platform,
        student["token"],
        "/api/v1/messages",
        params={"unread": False, "page_size": 100},
    ).json()
    assert only_unread["total"] == 1
    assert only_read["total"] == 1
    assert only_unread["items"][0]["id"] != target["id"]
    assert only_read["items"][0]["id"] == target["id"]

    # 非收件人（另一个学生／管理员）不能读取或标记本人的消息。
    other_view = all_messages(platform, other_student["token"])
    assert other_view == []
    for token in (other_student["token"], admin):
        denied = post(platform, token, f"/api/v1/messages/{target['id']}/read", {})
        assert denied.status_code == 404
    assert get(platform, student["token"], "/api/v1/messages/unread-count").json()[
        "count"
    ] == 1


def test_identity_admin_projection_requires_internal_token_and_is_minimal(
    platform: Platform,
    admin_id: int,
) -> None:
    unauthorized = httpx.get(
        f"{platform.url('identity')}/internal/users/admins", timeout=15
    )
    assert unauthorized.status_code == 401
    assert unauthorized.json()["code"] == "INTERNAL_UNAUTHORIZED"

    response = httpx.get(
        f"{platform.url('identity')}/internal/users/admins",
        headers=INTERNAL,
        timeout=15,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    items = body["items"]
    assert body["count"] == len(items) >= 1
    assert any(item["user_id"] == admin_id for item in items)
    for item in items:
        assert item["role"] == "admin"
        assert item["is_active"] is True
        assert "phone" not in item
        assert "password_hash" not in item
        assert "student_no" not in item or item["student_no"] is None


def test_outbox_worker_consumes_once_and_acks_pending_event(
    platform: Platform,
    admin: str,
    context: dict[str, int],
) -> None:
    student = new_student(platform, admin)
    staff = new_staff(platform, admin, context["unit_id"])
    consultation_id = submit_and_claim(
        platform,
        student_token=student["token"],
        staff_token=staff["token"],
        context=context,
    )
    final = post(
        platform,
        staff["token"],
        f"/api/v1/consultations/{consultation_id}/final-reply",
        {"content": "已完成检修，设备各项指标正常。"},
    )
    assert final.status_code == 200, final.text

    pending = httpx.get(
        f"{platform.url('consultation')}/internal/outbox/events",
        params={"limit": 500},
        headers=INTERNAL,
        timeout=20,
    )
    assert pending.status_code == 200, pending.text
    event = next(
        item
        for item in pending.json()["items"]
        if item["aggregate_id"] == consultation_id
        and item["event_type"] == "consultation.replied.v1"
    )
    assert event["payload"]["student_id"] == student["user_id"]
    assert "phone" not in jsonlib.dumps(event["payload"])
    assert "student_no" not in jsonlib.dumps(event["payload"])

    run_worker(platform, FUTURE)
    after = httpx.get(
        f"{platform.url('consultation')}/internal/outbox/events",
        params={"limit": 500},
        headers=INTERNAL,
        timeout=20,
    )
    assert event["id"] not in {item["id"] for item in after.json()["items"]}

    run_worker(platform, FUTURE)
    closings = [
        message
        for message in all_messages(
            platform, student["token"], type="consultation_closed"
        )
        if message["consultation_id"] == consultation_id
    ]
    assert len(closings) == 1

    unauthorized = httpx.get(
        f"{platform.url('consultation')}/internal/outbox/events", timeout=15
    )
    assert unauthorized.status_code == 401


def test_privacy_decision_sends_in_app_messages_to_requester_once(
    platform: Platform,
    admin: str,
    context: dict[str, int],
) -> None:
    student = new_student(platform, admin)
    staff = new_staff(platform, admin, context["unit_id"])
    phone = "13912345678"
    created = post(
        platform,
        student["token"],
        "/api/v1/consultations",
        {
            "type": "consultation",
            "topic_id": context["topic_id"],
            "unit_id": context["unit_id"],
            "content": "宿舍热水供应异常，希望后勤尽快检修并反馈处理结果。",
            "visibility": "public",
            "identity_visible_to_unit": True,
            "phone_included": False,
            "image_ids": [],
            "confirm_visibility": True,
        },
    )
    assert created.status_code == 201, created.text
    consultation_id = int(created.json()["consultation_id"])
    assert post(
        platform, staff["token"], f"/api/v1/consultations/{consultation_id}/claim"
    ).status_code == 200
    assert (
        post(
            platform,
            staff["token"],
            f"/api/v1/consultations/{consultation_id}/progress",
            {"content": f"已联系维修班组，电话 {phone}。"},
        ).status_code
        == 200
    )
    assert (
        post(
            platform,
            staff["token"],
            f"/api/v1/consultations/{consultation_id}/final-reply",
            {"content": "热水管道已检修完成，供应恢复正常。"},
        ).status_code
        == 200
    )

    request = post(
        platform,
        student["token"],
        "/api/v1/privacy-requests",
        {
            "consultation_id": consultation_id,
            "request_type": "redact",
            "reason": "阶段进展包含联系电话，申请打码处理",
        },
    )
    assert request.status_code == 201, request.text
    request_id = request.json()["id"]
    approved = httpx.patch(
        f"{platform.gateway_url}/api/v1/privacy-requests/{request_id}",
        headers=auth(admin),
        json={
            "status": "approved",
            "decision_reason": "同意打码并同步处理公开进展",
            "redacted_content": "宿舍热水供应异常，希望尽快检修并反馈处理结果。",
        },
        timeout=20,
    )
    assert approved.status_code == 200, approved.text

    run_worker(platform, FUTURE)
    messages = [
        message
        for message in all_messages(platform, student["token"], type="privacy_decided")
        if message["consultation_id"] == consultation_id
    ]
    assert len(messages) == 1
    approved_message = messages[0]
    assert approved_message["title"] == "隐私申请已通过"
    assert "已通过" in approved_message["body"]
    assert f"#{consultation_id}" in approved_message["body"]
    assert phone not in approved_message["body"]
    assert "宿舍热水" not in approved_message["body"]

    # 驳回同样通知申请人；重复执行 worker 不重复产生消息。
    second_request = post(
        platform,
        student["token"],
        "/api/v1/privacy-requests",
        {
            "consultation_id": consultation_id,
            "request_type": "visibility_change",
            "reason": "再次申请转受限，用于验证驳回消息",
        },
    )
    assert second_request.status_code == 201, second_request.text
    rejected = httpx.patch(
        f"{platform.gateway_url}/api/v1/privacy-requests/{second_request.json()['id']}",
        headers=auth(admin),
        json={"status": "rejected", "decision_reason": "公开内容已打码，无需转受限"},
        timeout=20,
    )
    assert rejected.status_code == 200, rejected.text
    later = FUTURE + timedelta(minutes=1)
    run_worker(platform, later)
    messages = [
        message
        for message in all_messages(platform, student["token"], type="privacy_decided")
        if message["consultation_id"] == consultation_id
    ]
    assert len(messages) == 2
    assert {message["title"] for message in messages} == {"隐私申请已通过", "隐私申请已驳回"}
    assert all(message["type"] == "privacy_decided" for message in messages)
    assert all(message["is_read"] is False for message in messages)
    run_worker(platform, later + timedelta(minutes=1))
    assert (
        len(
            [
                message
                for message in all_messages(
                    platform, student["token"], type="privacy_decided"
                )
                if message["consultation_id"] == consultation_id
            ]
        )
        == 2
    )


def test_worker_records_failed_scan_instead_of_pretending_no_due(platform: Platform) -> None:
    class FailingClient:
        def get_json(self, *args, **kwargs):
            raise AppError(ErrorCode.SERVICE_UNAVAILABLE, "模拟超时清单不可用")

    engine = _engine(platform, "notification")
    Session = sessionmaker(bind=engine)
    try:
        with Session() as session:
            settings = SimpleNamespace(
                worker_batch_size=10,
                worker_max_attempts=2,
                worker_base_backoff_seconds=5,
            )
            with pytest.raises(AppError):
                run_cycle(
                    session,
                    consultation=FailingClient(),
                    identity=FailingClient(),
                    at=FUTURE,
                    settings=settings,
                )
            row = session.execute(
                sa.text(
                    "SELECT status, error FROM deadline_scans "
                    "ORDER BY id DESC LIMIT 1"
                )
            ).one()
    finally:
        engine.dispose()
    assert row[0] == "failed"
    assert "模拟超时清单不可用" in (row[1] or "")


def test_dispatch_task_retries_with_backoff_then_fails_at_limit(platform: Platform) -> None:
    engine = _engine(platform, "notification")
    dedup_key = f"it-f05-malformed-{uuid.uuid4().hex}"
    at = datetime(2031, 7, 1, 4, 0, tzinfo=timezone.utc)
    try:
        with engine.begin() as connection:
            connection.execute(
                sa.text(
                    "INSERT INTO dispatch_tasks "
                    "(task_type, dedup_key, consultation_id, payload, status, attempts, "
                    " next_attempt_at) "
                    "VALUES ('supervision_timeout', :key, 1, '{}'::jsonb, 'pending', 0, :at)"
                ),
                {"key": dedup_key, "at": at},
            )
        run_worker(platform, at)
        with engine.connect() as connection:
            first = connection.execute(
                sa.text(
                    "SELECT attempts, status, last_error, next_attempt_at "
                    "FROM dispatch_tasks WHERE dedup_key = :key"
                ),
                {"key": dedup_key},
            ).one()
        assert first[0] == 1
        assert first[1] == "pending"
        assert first[2] and "consultation_id" in first[2]
        assert first[3] > at
        retry_at = first[3]

        run_worker(platform, retry_at)
        with engine.connect() as connection:
            second = connection.execute(
                sa.text(
                    "SELECT attempts, status, last_error, completed_at "
                    "FROM dispatch_tasks WHERE dedup_key = :key"
                ),
                {"key": dedup_key},
            ).one()
        assert second[0] == 2
        assert second[1] == "failed"
        assert second[2] and "consultation_id" in second[2]
        assert second[3] is None
    finally:
        engine.dispose()


def test_deadline_setting_change_does_not_recalculate_existing_stage(
    platform: Platform,
    admin: str,
    context: dict[str, int],
) -> None:
    student = new_student(platform, admin)
    staff = new_staff(platform, admin, context["unit_id"])
    consultation_id = submit_and_claim(
        platform,
        student_token=student["token"],
        staff_token=staff["token"],
        context=context,
    )
    before = consultation_row(platform, consultation_id)
    current_response = get(platform, admin, "/api/v1/deadline-settings")
    assert current_response.status_code == 200, current_response.text
    current = current_response.json()["current"]
    original_workdays = int(current["workdays"])
    changed_workdays = 5 if original_workdays != 5 else 6

    try:
        changed = httpx.put(
            f"{platform.gateway_url}/api/v1/deadline-settings",
            headers=auth(admin),
            json={
                "workdays": changed_workdays,
                "note": "F05 集成测试变更时限版本",
                "reason": "验证旧阶段规则版本不追溯",
            },
            timeout=15,
        )
        assert changed.status_code == 200, changed.text
        assert int(changed.json()["version"]) > int(current["version"])
        after = consultation_row(platform, consultation_id)
        assert after["stage_due_at"] == before["stage_due_at"]
        assert after["stage_rule_version"] == before["stage_rule_version"]
        assert consultation_id in due_ids(
            platform,
            next_day_at(before["stage_due_at"].isoformat()),
            rule_version=before["stage_rule_version"],
        )
    finally:
        restored = httpx.put(
            f"{platform.gateway_url}/api/v1/deadline-settings",
            headers=auth(admin),
            json={
                "workdays": original_workdays,
                "note": "F05 集成测试恢复时限",
                "reason": "恢复集成测试前的时限设置",
            },
            timeout=15,
        )
        assert restored.status_code == 200, restored.text
