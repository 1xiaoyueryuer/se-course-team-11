def test_s1_docs_and_unit_directory_are_available(client, register_student):
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200

    student = register_student("20219001", "13900000001")
    response = client.get("/api/v1/units", headers=student["headers"])
    assert response.status_code == 200, response.text
    units = response.json()["items"]
    assert len(units) == 58
    assert sum(unit["unit_type"] == "department" for unit in units) == 32
    assert sum(unit["unit_type"] == "college" for unit in units) == 26


def test_s1_closed_loop_from_student_submission_to_staff_close(
    client, seeded_units, staff_factory, register_student, login
):
    student = register_student("20219002", "13900000002", display_name="验收学生")
    staff_factory("hqglzx", password="StaffPass123", display_name="后勤联系人")
    staff_headers = login("hqglzx", "StaffPass123")
    unit_id = seeded_units["hqglzx"].id
    image_bytes = b"acceptance-image-bytes"

    create_response = client.post(
        "/api/v1/tickets",
        headers=student["headers"],
        data={
            "unit_id": str(unit_id),
            "content": "图书馆闭馆时间与借阅规则需要人工确认。",
            "contact_phone": "13900000002",
        },
        files=[("images", ("evidence.png", image_bytes, "image/png"))],
    )
    assert create_response.status_code == 201, create_response.text
    created = create_response.json()
    ticket_id = created["ticket"]["id"]
    assert created["ticket"]["public_no"].startswith("BZ-")
    assert created["ticket"]["status"] == "submitted"
    assert len(created["images"]) == 1

    staff_list = client.get(
        "/api/v1/staff/tickets",
        headers=staff_headers,
        params={"status": "submitted"},
    )
    assert staff_list.status_code == 200, staff_list.text
    assert any(item["id"] == ticket_id for item in staff_list.json()["items"])

    accept_response = client.post(
        f"/api/v1/staff/tickets/{ticket_id}/events",
        headers=staff_headers,
        json={"event_type": "accept"},
    )
    assert accept_response.status_code == 200, accept_response.text
    assert accept_response.json()["ticket"]["status"] == "processing"
    assert set(accept_response.json()["allowed_actions"]) == {"reply", "close"}

    reply_response = client.post(
        f"/api/v1/staff/tickets/{ticket_id}/events",
        headers=staff_headers,
        json={"event_type": "reply", "content": "已核实，图书馆周末正常开放。"},
    )
    assert reply_response.status_code == 200, reply_response.text
    assert reply_response.json()["ticket"]["status"] == "replied"

    close_response = client.post(
        f"/api/v1/staff/tickets/{ticket_id}/events",
        headers=staff_headers,
        json={"event_type": "close"},
    )
    assert close_response.status_code == 200, close_response.text
    assert close_response.json()["ticket"]["status"] == "closed"
    assert close_response.json()["allowed_actions"] == []

    detail_response = client.get(
        f"/api/v1/tickets/{ticket_id}", headers=student["headers"]
    )
    assert detail_response.status_code == 200, detail_response.text
    detail = detail_response.json()
    assert detail["ticket"]["status"] == "closed"
    assert detail["student"]["student_no"] == "20219002"
    assert [event["event_type"] for event in detail["events"]] == [
        "submit",
        "accept",
        "reply",
        "close",
    ]
    assert "allowed_actions" not in detail

    image_response = client.get(
        f"/api/v1/tickets/{ticket_id}/images/{detail['images'][0]['id']}",
        headers=student["headers"],
    )
    assert image_response.status_code == 200
    assert image_response.headers["content-type"] == "image/png"
    assert image_response.content == image_bytes


def test_s1_public_visibility_and_staff_isolation(
    client, seeded_units, staff_factory, register_student, login
):
    student_a = register_student("20219003", "13900000003", display_name="学生甲")
    student_b = register_student("20219004", "13900000004", display_name="学生乙")
    staff_factory("hqglzx", password="StaffPass123", display_name="后勤联系人")
    staff_factory("jwc", password="JwcPass123", display_name="教务联系人")
    own_staff_headers = login("hqglzx", "StaffPass123")
    other_staff_headers = login("jwc", "JwcPass123")

    create_response = client.post(
        "/api/v1/tickets",
        headers=student_a["headers"],
        data={
            "unit_id": str(seeded_units["hqglzx"].id),
            "content": "这是一条用于验证公开可见性与身份隐藏的咨询问题。",
            "contact_phone": "13900000003",
        },
    )
    assert create_response.status_code == 201, create_response.text
    ticket_id = create_response.json()["ticket"]["id"]

    public_list = client.get("/api/v1/tickets", headers=student_b["headers"])
    assert public_list.status_code == 200, public_list.text
    assert any(item["id"] == ticket_id for item in public_list.json()["items"])

    public_detail = client.get(
        f"/api/v1/tickets/{ticket_id}", headers=student_b["headers"]
    )
    assert public_detail.status_code == 200, public_detail.text
    public_body = public_detail.json()
    assert public_body["student"] is None
    assert public_body["ticket"]["contact_phone"] is None

    assert (
        client.get("/api/v1/staff/tickets", headers=student_a["headers"]).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/staff/tickets/{ticket_id}", headers=other_staff_headers
        ).status_code
        == 404
    )
    assert (
        client.get(
            "/api/v1/staff/tickets",
            headers=other_staff_headers,
            params={"unit_id": seeded_units["hqglzx"].id},
        ).status_code
        == 403
    )

    own_detail = client.get(
        f"/api/v1/staff/tickets/{ticket_id}", headers=own_staff_headers
    )
    assert own_detail.status_code == 200, own_detail.text
    assert own_detail.json()["student"]["student_no"] == "20219003"
    assert own_detail.json()["ticket"]["contact_phone"] == "13900000003"
