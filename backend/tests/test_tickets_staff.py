from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import Ticket

CONTENT = "这是一条供单位处理的完整咨询问题正文。"
PNG_BYTES = b"\x89PNG\r\n\x1a\nstaff-image"


def _image_files():
    return [("images", ("报修照片.png", PNG_BYTES, "image/png"))]


def _unit_id(seeded_units, code):
    return seeded_units[code].id


def test_staff_list_and_detail_are_scoped_to_own_unit(
    client, register_student, staff_factory, login, seeded_units, create_ticket
):
    student = register_student(phone="13700000001")
    staff_factory("hqglzx")
    staff_factory("tyxy")
    hq_headers = login("hqglzx", "StaffPass123")
    ty_headers = login("tyxy", "StaffPass123")

    created = create_ticket(
        student["headers"],
        _unit_id(seeded_units, "hqglzx"),
        content=CONTENT,
        contact_phone="13912345678",
        images=_image_files(),
    )
    assert created.status_code == 201
    ticket_id = created.json()["ticket"]["id"]
    image_id = created.json()["images"][0]["id"]

    listing = client.get("/api/v1/staff/tickets", headers=hq_headers)
    assert listing.status_code == 200
    body = listing.json()
    assert body["total"] == 1
    item = body["items"][0]
    assert set(item) == {
        "id",
        "public_no",
        "student",
        "contact_phone",
        "content_excerpt",
        "status",
        "last_event_at",
        "created_at",
    }
    assert item["student"] == {"student_no": "20210001", "display_name": "测试学生"}
    assert item["contact_phone"] == "13912345678"
    assert item["last_event_at"]

    other_listing = client.get("/api/v1/staff/tickets", headers=ty_headers)
    assert other_listing.json()["total"] == 0

    own_detail = client.get(f"/api/v1/staff/tickets/{ticket_id}", headers=hq_headers)
    assert own_detail.status_code == 200
    detail = own_detail.json()
    assert detail["ticket"]["content"] == CONTENT
    assert detail["ticket"]["contact_phone"] == "13912345678"
    assert detail["student"] == {"student_no": "20210001", "display_name": "测试学生"}
    assert detail["allowed_actions"] == ["accept", "reply", "close"]
    assert len(detail["images"]) == 1
    assert [event["event_type"] for event in detail["events"]] == ["submit"]

    other_detail = client.get(f"/api/v1/staff/tickets/{ticket_id}", headers=ty_headers)
    assert other_detail.status_code == 404
    assert other_detail.json()["error"]["code"] == "TICKET_NOT_FOUND"

    own_image = client.get(f"/api/v1/tickets/{ticket_id}/images/{image_id}", headers=hq_headers)
    assert own_image.status_code == 200
    other_image = client.get(f"/api/v1/tickets/{ticket_id}/images/{image_id}", headers=ty_headers)
    assert other_image.status_code == 404
    public_image = client.get(f"/api/v1/tickets/{ticket_id}/images/{image_id}", headers=student["headers"])
    assert public_image.status_code == 200

    wrong_unit = client.get(
        "/api/v1/staff/tickets",
        params={"unit_id": _unit_id(seeded_units, "hqglzx")},
        headers=ty_headers,
    )
    assert wrong_unit.status_code == 403
    assert wrong_unit.json()["error"]["code"] == "FORBIDDEN_ROLE"
    own_unit = client.get(
        "/api/v1/staff/tickets",
        params={"unit_id": _unit_id(seeded_units, "hqglzx")},
        headers=hq_headers,
    )
    assert own_unit.status_code == 200

    other_staff_public_list = client.get("/api/v1/tickets", headers=ty_headers)
    assert other_staff_public_list.json()["total"] == 0
    other_staff_public_detail = client.get(f"/api/v1/tickets/{ticket_id}", headers=ty_headers)
    assert other_staff_public_detail.status_code == 404

    assert client.get("/api/v1/staff/tickets").status_code == 401
    missing = client.get("/api/v1/staff/tickets/999999", headers=hq_headers)
    assert missing.status_code == 404


def test_state_machine_accept_reply_reply_and_close(
    client, register_student, staff_factory, login, seeded_units, create_ticket
):
    student = register_student()
    staff_factory("hqglzx")
    headers = login("hqglzx", "StaffPass123")
    created = create_ticket(student["headers"], _unit_id(seeded_units, "hqglzx"), content=CONTENT)
    ticket_id = created.json()["ticket"]["id"]

    accepted = client.post(
        f"/api/v1/staff/tickets/{ticket_id}/events",
        headers=headers,
        json={"event_type": "accept", "content": "内容应被忽略"},
    )
    assert accepted.status_code == 200, accepted.text
    body = accepted.json()
    assert body["ticket"]["status"] == "processing"
    assert body["allowed_actions"] == ["reply", "close"]
    assert body["event"]["event_type"] == "accept"
    assert body["event"]["status_after"] == "processing"
    assert body["event"]["content"] is None
    assert body["event"]["actor_unit"]["name"] == "后勤管理服务中心"

    duplicate_accept = client.post(
        f"/api/v1/staff/tickets/{ticket_id}/events",
        headers=headers,
        json={"event_type": "accept"},
    )
    assert duplicate_accept.status_code == 409
    error = duplicate_accept.json()["error"]
    assert error["code"] == "TICKET_STATUS_CONFLICT"
    assert error["details"]["allowed_actions"] == ["reply", "close"]

    replied = client.post(
        f"/api/v1/staff/tickets/{ticket_id}/events",
        headers=headers,
        json={"event_type": "reply", "content": " 已收到，正在安排处理。 "},
    )
    assert replied.status_code == 200
    assert replied.json()["ticket"]["status"] == "replied"
    assert replied.json()["event"]["content"] == "已收到，正在安排处理。"
    assert replied.json()["allowed_actions"] == ["reply", "close"]

    student_detail = client.get(f"/api/v1/tickets/{ticket_id}", headers=student["headers"])
    assert student_detail.json()["ticket"]["status"] == "replied"
    assert student_detail.json()["events"][-1]["content"] == "已收到，正在安排处理。"
    assert "allowed_actions" not in student_detail.json()

    appended = client.post(
        f"/api/v1/staff/tickets/{ticket_id}/events",
        headers=headers,
        json={"event_type": "reply", "content": "补充：预计下午到场。"},
    )
    assert appended.status_code == 200
    assert appended.json()["ticket"]["status"] == "replied"
    assert appended.json()["event"]["event_type"] == "reply"

    closed = client.post(
        f"/api/v1/staff/tickets/{ticket_id}/events",
        headers=headers,
        json={"event_type": "close"},
    )
    assert closed.status_code == 200
    assert closed.json()["ticket"]["status"] == "closed"
    assert closed.json()["allowed_actions"] == []
    assert closed.json()["event"]["event_type"] == "close"
    assert closed.json()["event"]["content"] is None

    closed_again = client.post(
        f"/api/v1/staff/tickets/{ticket_id}/events",
        headers=headers,
        json={"event_type": "reply", "content": "不应成功"},
    )
    assert closed_again.status_code == 409
    assert closed_again.json()["error"]["details"]["allowed_actions"] == []

    detail = client.get(f"/api/v1/staff/tickets/{ticket_id}", headers=headers)
    assert [event["event_type"] for event in detail.json()["events"]] == [
        "submit",
        "accept",
        "reply",
        "reply",
        "close",
    ]
    assert detail.json()["allowed_actions"] == []

    with SessionLocal() as db:
        ticket = db.scalar(select(Ticket).where(Ticket.id == ticket_id))
        assert ticket.status == "closed"


def test_event_validation_and_state_conflicts(
    client, register_student, staff_factory, login, seeded_units, create_ticket
):
    student = register_student()
    staff_factory("hqglzx")
    staff_factory("tyxy")
    headers = login("hqglzx", "StaffPass123")
    other_headers = login("tyxy", "StaffPass123")

    ticket_id = create_ticket(
        student["headers"], _unit_id(seeded_units, "hqglzx"), content=CONTENT
    ).json()["ticket"]["id"]

    missing_reply_content = client.post(
        f"/api/v1/staff/tickets/{ticket_id}/events",
        headers=headers,
        json={"event_type": "reply"},
    )
    assert missing_reply_content.status_code == 422
    assert "content" in missing_reply_content.json()["error"]["details"]

    blank_reply = client.post(
        f"/api/v1/staff/tickets/{ticket_id}/events",
        headers=headers,
        json={"event_type": "reply", "content": "   "},
    )
    assert blank_reply.status_code == 422

    too_long = client.post(
        f"/api/v1/staff/tickets/{ticket_id}/events",
        headers=headers,
        json={"event_type": "reply", "content": "字" * 2001},
    )
    assert too_long.status_code == 422
    assert "content" in too_long.json()["error"]["details"]

    invalid_type = client.post(
        f"/api/v1/staff/tickets/{ticket_id}/events",
        headers=headers,
        json={"event_type": "submit", "content": "不允许"},
    )
    assert invalid_type.status_code == 422

    close_without_content = client.post(
        f"/api/v1/staff/tickets/{ticket_id}/events",
        headers=headers,
        json={"event_type": "close"},
    )
    assert close_without_content.status_code == 422
    assert "content" in close_without_content.json()["error"]["details"]

    closed = client.post(
        f"/api/v1/staff/tickets/{ticket_id}/events",
        headers=headers,
        json={"event_type": "close", "content": "不属于本单位受理范围。"},
    )
    assert closed.status_code == 200
    assert closed.json()["event"]["content"] == "不属于本单位受理范围。"

    other_unit = client.post(
        f"/api/v1/staff/tickets/{ticket_id}/events",
        headers=other_headers,
        json={"event_type": "accept"},
    )
    assert other_unit.status_code == 404

    second_id = create_ticket(
        student["headers"], _unit_id(seeded_units, "hqglzx"), content=CONTENT
    ).json()["ticket"]["id"]
    client.post(
        f"/api/v1/staff/tickets/{second_id}/events",
        headers=headers,
        json={"event_type": "accept"},
    )
    processing_close = client.post(
        f"/api/v1/staff/tickets/{second_id}/events",
        headers=headers,
        json={"event_type": "close"},
    )
    assert processing_close.status_code == 422

    third_id = create_ticket(
        student["headers"], _unit_id(seeded_units, "hqglzx"), content=CONTENT
    ).json()["ticket"]["id"]
    direct_reply = client.post(
        f"/api/v1/staff/tickets/{third_id}/events",
        headers=headers,
        json={"event_type": "reply", "content": "直接回复。"},
    )
    assert direct_reply.status_code == 200
    assert direct_reply.json()["ticket"]["status"] == "replied"
    accept_after_reply = client.post(
        f"/api/v1/staff/tickets/{third_id}/events",
        headers=headers,
        json={"event_type": "accept"},
    )
    assert accept_after_reply.status_code == 409


def test_staff_event_ignores_privilege_fields_and_checks_ownership(
    client, register_student, staff_factory, login, seeded_units, create_ticket
):
    student = register_student()
    staff_factory("hqglzx")
    headers = login("hqglzx", "StaffPass123")
    ticket_id = create_ticket(
        student["headers"], _unit_id(seeded_units, "hqglzx"), content=CONTENT
    ).json()["ticket"]["id"]

    response = client.post(
        f"/api/v1/staff/tickets/{ticket_id}/events",
        headers=headers,
        json={
            "event_type": "accept",
            "content": "忽略",
            "unit_id": _unit_id(seeded_units, "tyxy"),
            "student_id": 999999,
            "status": "closed",
        },
    )
    assert response.status_code == 200
    assert response.json()["ticket"]["status"] == "processing"
    with SessionLocal() as db:
        ticket = db.scalar(select(Ticket).where(Ticket.id == ticket_id))
        assert ticket.status == "processing"
        assert ticket.unit_id == _unit_id(seeded_units, "hqglzx")


def test_staff_list_filters_sorts_paginates_and_shows_last_event(
    client, register_student, staff_factory, login, seeded_units, create_ticket
):
    owner = register_student()
    other = register_student()
    staff_factory("hqglzx")
    headers = login("hqglzx", "StaffPass123")

    first = create_ticket(
        owner["headers"],
        _unit_id(seeded_units, "hqglzx"),
        content="关于食堂饭菜价格的咨询，希望尽快回复。",
    ).json()["ticket"]["id"]
    second = create_ticket(
        owner["headers"],
        _unit_id(seeded_units, "hqglzx"),
        content="关于图书馆借阅时间的咨询，希望尽快回复。",
    ).json()["ticket"]["id"]
    third = create_ticket(
        other["headers"],
        _unit_id(seeded_units, "hqglzx"),
        content="关于宿舍维修报修的咨询，希望尽快回复。",
    ).json()["ticket"]["id"]
    create_ticket(
        owner["headers"],
        _unit_id(seeded_units, "tyxy"),
        content="关于体育场馆开放时间的咨询，希望尽快回复。",
    )

    client.post(
        f"/api/v1/staff/tickets/{first}/events",
        headers=headers,
        json={"event_type": "accept"},
    )
    client.post(
        f"/api/v1/staff/tickets/{second}/events",
        headers=headers,
        json={"event_type": "reply", "content": "已回复。"},
    )

    listing = client.get("/api/v1/staff/tickets", headers=headers)
    assert listing.json()["total"] == 3
    assert [item["id"] for item in listing.json()["items"]] == [third, second, first]

    by_status = client.get(
        "/api/v1/staff/tickets", params={"status": "submitted"}, headers=headers
    )
    assert by_status.json()["total"] == 1
    assert by_status.json()["items"][0]["id"] == third

    by_keyword = client.get(
        "/api/v1/staff/tickets", params={"keyword": "维修"}, headers=headers
    )
    assert by_keyword.json()["total"] == 1
    assert by_keyword.json()["items"][0]["id"] == third

    oldest = client.get(
        "/api/v1/staff/tickets", params={"sort": "oldest"}, headers=headers
    )
    assert [item["id"] for item in oldest.json()["items"]] == [first, second, third]

    page_two = client.get(
        "/api/v1/staff/tickets",
        params={"page": 2, "page_size": 2},
        headers=headers,
    )
    assert page_two.json()["total"] == 3
    assert [item["id"] for item in page_two.json()["items"]] == [first]

    assert (
        client.get("/api/v1/staff/tickets", params={"page_size": 51}, headers=headers).status_code
        == 422
    )
    assert (
        client.get("/api/v1/staff/tickets", params={"status": "unknown"}, headers=headers).status_code
        == 422
    )
