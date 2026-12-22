"""S1 acceptance flow exercised end to end through the gateway with real services."""

CONTENT = "这是一条通过网关提交的完整咨询问题正文。"


def unit_id(api, headers, code="hqglzx"):
    status, body, _ = api.get("/api/v1/units", headers=headers)
    assert status == 200, body
    return next(item["id"] for item in body["items"] if item["code"] == code)


def test_full_s1_loop_through_gateway(
    api,
    register_student,
    staff_headers,
    other_staff_headers,
    submit_ticket,
    png_bytes,
):
    owner = register_student(student_no="20210001", phone="13700000001")
    viewer = register_student(student_no="20210002", phone="13700000002")
    hq_unit_id = unit_id(api, owner["headers"], "hqglzx")

    status, body, _ = submit_ticket(
        owner["headers"],
        hq_unit_id,
        content=CONTENT,
        contact_phone="13912345678",
        images=[("images", ("报修照片.png", png_bytes, "image/png"))],
    )
    assert status == 201, body
    ticket = body["ticket"]
    ticket_id = ticket["id"]
    image_id = body["images"][0]["id"]
    assert ticket["public_no"] == "BZ-00000001"
    assert ticket["unit"] == {"id": hq_unit_id, "name": "后勤管理服务中心"}
    assert ticket["status"] == "submitted"
    assert body["student"] == {"student_no": "20210001", "display_name": "集成测试学生"}
    assert [event["event_type"] for event in body["events"]] == ["submit"]

    # Owner sees the reserved phone; another student does not.
    status, owner_detail, _ = api.get(f"/api/v1/tickets/{ticket_id}", headers=owner["headers"])
    assert status == 200
    assert owner_detail["ticket"]["contact_phone"] == "13912345678"
    status, viewer_detail, _ = api.get(f"/api/v1/tickets/{ticket_id}", headers=viewer["headers"])
    assert status == 200
    assert viewer_detail["ticket"]["contact_phone"] is None
    assert viewer_detail["student"] is None

    status, viewer_list, _ = api.get("/api/v1/tickets", headers=viewer["headers"])
    assert status == 200
    assert viewer_list["total"] == 1
    assert viewer_list["items"][0]["image_count"] == 1

    status, image, headers = api.get(
        f"/api/v1/tickets/{ticket_id}/images/{image_id}", headers=viewer["headers"]
    )
    assert status == 200
    assert image == png_bytes
    assert headers["content-type"] == "image/png"

    status, mine, _ = api.get("/api/v1/tickets/mine", headers=owner["headers"])
    assert status == 200
    assert mine["total"] == 1
    assert mine["items"][0]["last_event_at"]

    # Staff of the owning unit sees the ticket; another unit does not.
    status, staff_list, _ = api.get("/api/v1/staff/tickets", headers=staff_headers)
    assert status == 200
    assert staff_list["total"] == 1
    assert staff_list["items"][0]["student"] == {
        "student_no": "20210001",
        "display_name": "集成测试学生",
    }

    status, other_list, _ = api.get("/api/v1/staff/tickets", headers=other_staff_headers)
    assert status == 200
    assert other_list["total"] == 0

    status, other_detail, _ = api.get(
        f"/api/v1/staff/tickets/{ticket_id}", headers=other_staff_headers
    )
    assert status == 404
    assert other_detail["error"]["code"] == "TICKET_NOT_FOUND"

    status, other_image, _ = api.get(
        f"/api/v1/tickets/{ticket_id}/images/{image_id}", headers=other_staff_headers
    )
    assert status == 404

    status, accepted, _ = api.post(
        f"/api/v1/staff/tickets/{ticket_id}/events",
        headers=staff_headers,
        json={"event_type": "accept"},
    )
    assert status == 200, accepted
    assert accepted["ticket"]["status"] == "processing"
    assert accepted["event"]["actor_unit"] == {"id": hq_unit_id, "name": "后勤管理服务中心"}

    status, conflict, _ = api.post(
        f"/api/v1/staff/tickets/{ticket_id}/events",
        headers=staff_headers,
        json={"event_type": "accept"},
    )
    assert status == 409
    assert conflict["error"]["code"] == "TICKET_STATUS_CONFLICT"
    assert conflict["error"]["details"]["allowed_actions"] == ["reply", "close"]

    status, replied, _ = api.post(
        f"/api/v1/staff/tickets/{ticket_id}/events",
        headers=staff_headers,
        json={"event_type": "reply", "content": "已收到，正在安排处理。"},
    )
    assert status == 200
    assert replied["ticket"]["status"] == "replied"

    status, student_after_reply, _ = api.get(
        f"/api/v1/tickets/{ticket_id}", headers=owner["headers"]
    )
    assert status == 200
    assert student_after_reply["ticket"]["status"] == "replied"
    assert student_after_reply["events"][-1]["content"] == "已收到，正在安排处理。"
    assert "allowed_actions" not in student_after_reply

    status, closed, _ = api.post(
        f"/api/v1/staff/tickets/{ticket_id}/events",
        headers=staff_headers,
        json={"event_type": "close"},
    )
    assert status == 200
    assert closed["ticket"]["status"] == "closed"
    assert closed["allowed_actions"] == []

    status, owner_list, _ = api.get("/api/v1/tickets", headers=owner["headers"])
    assert status == 200
    assert owner_list["items"][0]["status"] == "closed"

    status, staff_detail, _ = api.get(
        f"/api/v1/staff/tickets/{ticket_id}", headers=staff_headers
    )
    assert status == 200
    assert [event["event_type"] for event in staff_detail["events"]] == [
        "submit",
        "accept",
        "reply",
        "close",
    ]
    assert staff_detail["events"][0]["actor_unit"]["name"] == "后勤管理服务中心"


def test_error_envelopes_through_the_gateway(api, register_student, submit_ticket):
    student = register_student(student_no="20210010", phone="13700000010")

    status, body, headers = api.get("/api/v1/tickets")
    assert status == 401
    assert body["error"]["code"] == "UNAUTHENTICATED"
    assert headers["www-authenticate"] == "Bearer"

    status, body, _ = api.get("/api/v1/tickets/999999", headers=student["headers"])
    assert status == 404
    assert body["error"]["code"] == "TICKET_NOT_FOUND"

    status, units, _ = api.get("/api/v1/units", headers=student["headers"])
    hq_unit_id = next(item["id"] for item in units["items"] if item["code"] == "hqglzx")
    status, body, _ = submit_ticket(student["headers"], hq_unit_id, content="太短")
    assert status == 422
    assert body["error"]["code"] == "VALIDATION_FAILED"
    assert "content" in body["error"]["details"]

    status, body, _ = api.post(
        "/api/v1/auth/register",
        json={"student_no": "x", "phone": "123", "password": "short"},
    )
    assert status == 422
    assert body["error"]["code"] == "VALIDATION_FAILED"


def test_password_change_then_login_with_new_password(api, register_student):
    student = register_student(student_no="20210020", phone="13700000020")

    status, me, _ = api.get("/api/v1/auth/me", headers=student["headers"])
    assert status == 200
    assert me["username"] == "20210020"
    assert me["role"] == "student"
    assert me["phone"] == "13700000020"

    status, body, _ = api.post(
        "/api/v1/auth/password",
        headers=student["headers"],
        json={"current_password": "Password123", "new_password": "NewPassword456"},
    )
    assert status == 200, body

    status, body, _ = api.post(
        "/api/v1/auth/login",
        json={"username": "20210020", "password": "Password123"},
    )
    assert status == 401
    assert body["error"]["code"] == "INVALID_CREDENTIALS"

    status, body, _ = api.post(
        "/api/v1/auth/login",
        json={"username": "20210020", "password": "NewPassword456"},
    )
    assert status == 200
    assert body["access_token"]


def test_role_boundaries_are_enforced_through_the_gateway(
    api, register_student, staff_headers, submit_ticket
):
    student = register_student(student_no="20210030", phone="13700000030")
    hq_unit_id = unit_id(api, student["headers"], "hqglzx")

    status, body, _ = submit_ticket(staff_headers, hq_unit_id)
    assert status == 403
    assert body["error"]["code"] == "FORBIDDEN_ROLE"

    status, body, _ = api.get("/api/v1/tickets/mine", headers=staff_headers)
    assert status == 403

    status, body, _ = api.get("/api/v1/staff/tickets", headers=student["headers"])
    assert status == 403
