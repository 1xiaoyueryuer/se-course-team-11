import os
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.main import app
from app.models import Ticket, TicketEvent, TicketImage, Unit

CONTENT = "这是一条完整的咨询问题正文。"
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"test-image-content"


def _image_files(count, mime="image/png", suffix="png"):
    return [
        ("images", (f"图片{index}.{suffix}", PNG_BYTES + str(index).encode(), mime))
        for index in range(count)
    ]


def _uploaded_files():
    root = Path(os.environ["UPLOAD_DIR"])
    return [path for path in root.rglob("*") if path.is_file()] if root.exists() else []


def test_create_ticket_with_images_returns_detail_and_generated_number(
    client, register_student, seeded_units, create_ticket
):
    student = register_student()
    response = create_ticket(
        student["headers"],
        seeded_units["hqglzx"].id,
        content=CONTENT,
        contact_phone="13912345678",
        images=_image_files(2),
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["ticket"]["id"] == 1
    assert body["ticket"]["public_no"] == "BZ-00000001"
    assert body["ticket"]["status"] == "submitted"
    assert body["ticket"]["content"] == CONTENT
    assert body["ticket"]["contact_phone"] == "13912345678"
    assert body["ticket"]["unit"] == {
        "id": seeded_units["hqglzx"].id,
        "name": "后勤管理服务中心",
    }
    assert body["student"] == {
        "student_no": "20210001",
        "display_name": "测试学生",
    }
    assert len(body["images"]) == 2
    assert {image["mime"] for image in body["images"]} == {"image/png"}
    assert [image["original_name"] for image in body["images"]] == ["图片0.png", "图片1.png"]
    assert len(body["events"]) == 1
    event = body["events"][0]
    assert event["event_type"] == "submit"
    assert event["status_after"] == "submitted"
    assert event["content"] is None
    assert event["actor_unit"] == {
        "id": seeded_units["hqglzx"].id,
        "name": "后勤管理服务中心",
    }
    assert event["created_at"]

    with SessionLocal() as db:
        ticket = db.scalar(select(Ticket))
        assert ticket is not None
        assert ticket.is_public is True
        assert ticket.student_id == student["user"]["id"]
        assert db.scalar(select(func.count(TicketImage.id))) == 2
        assert db.scalar(select(func.count(TicketEvent.id))) == 1
        images = db.scalars(select(TicketImage)).all()
        assert all(len(image.sha256) == 64 for image in images)
        for image in images:
            assert (Path(os.environ["UPLOAD_DIR"]) / image.storage_path).is_file()

    files = _uploaded_files()
    assert len(files) == 2
    assert all(path.suffix == ".png" for path in files)


def test_create_ticket_defaults_contact_phone_and_ignores_extra_fields(
    client, register_student, seeded_units, create_ticket
):
    student = register_student(phone="13700000001")
    response = create_ticket(
        student["headers"],
        seeded_units["hqglzx"].id,
        content=CONTENT,
        is_public=False,
        status="closed",
        student_id=999999,
        role="staff",
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["ticket"]["contact_phone"] == "13700000001"
    assert body["student"]["student_no"] == "20210001"
    assert body["ticket"]["status"] == "submitted"

    with SessionLocal() as db:
        ticket = db.scalar(select(Ticket))
        assert ticket.is_public is True
        assert ticket.status == "submitted"
        assert ticket.student_id == student["user"]["id"]
        assert ticket.unit_id == seeded_units["hqglzx"].id


def test_create_ticket_validates_content_phone_and_unit(
    client, register_student, seeded_units, create_ticket
):
    student = register_student()
    headers = student["headers"]

    too_short = create_ticket(headers, seeded_units["hqglzx"].id, content="一二三四五六七八九")
    assert too_short.status_code == 422
    assert too_short.json()["error"]["code"] == "VALIDATION_FAILED"
    assert "content" in too_short.json()["error"]["details"]

    too_long = create_ticket(headers, seeded_units["hqglzx"].id, content="字" * 2001)
    assert too_long.status_code == 422
    assert "content" in too_long.json()["error"]["details"]

    bad_phone = create_ticket(
        headers, seeded_units["hqglzx"].id, content=CONTENT, contact_phone="1" * 21
    )
    assert bad_phone.status_code == 422
    assert "contact_phone" in bad_phone.json()["error"]["details"]

    unknown_unit = create_ticket(headers, 999999, content=CONTENT)
    assert unknown_unit.status_code == 404
    assert unknown_unit.json()["error"]["code"] == "UNIT_NOT_FOUND"

    with SessionLocal() as db:
        unit = db.scalar(select(Unit).where(Unit.code == "tyxy"))
        unit.is_active = False
        db.commit()
    inactive_unit = create_ticket(headers, unit.id, content=CONTENT)
    assert inactive_unit.status_code == 404
    assert inactive_unit.json()["error"]["code"] == "UNIT_NOT_FOUND"

    unauthenticated = create_ticket({}, seeded_units["hqglzx"].id, content=CONTENT)
    assert unauthenticated.status_code == 401
    assert unauthenticated.json()["error"]["code"] == "UNAUTHENTICATED"

    with SessionLocal() as db:
        assert db.scalar(select(func.count(Ticket.id))) == 0
    assert _uploaded_files() == []


def test_create_ticket_accepts_content_length_boundaries(
    client, register_student, seeded_units, create_ticket
):
    student = register_student()
    headers = student["headers"]

    minimum = create_ticket(headers, seeded_units["hqglzx"].id, content="一二三四五六七八九十")
    assert minimum.status_code == 201

    maximum = create_ticket(headers, seeded_units["hqglzx"].id, content="字" * 2000)
    assert maximum.status_code == 201
    assert maximum.json()["ticket"]["content"] == "字" * 2000


def test_invalid_images_are_rejected_without_leaving_files(
    client, register_student, seeded_units, create_ticket, monkeypatch
):
    student = register_student()
    headers = student["headers"]

    too_many = create_ticket(
        headers, seeded_units["hqglzx"].id, content=CONTENT, images=_image_files(4)
    )
    assert too_many.status_code == 400
    assert too_many.json()["error"]["code"] == "IMAGE_COUNT_EXCEEDED"

    unsupported = create_ticket(
        headers,
        seeded_units["hqglzx"].id,
        content=CONTENT,
        images=[("images", ("note.txt", b"not an image", "text/plain"))],
    )
    assert unsupported.status_code == 415
    assert unsupported.json()["error"]["code"] == "IMAGE_TYPE_UNSUPPORTED"

    settings = get_settings()
    monkeypatch.setattr(settings, "max_image_mb", 1)
    too_large = create_ticket(
        headers,
        seeded_units["hqglzx"].id,
        content=CONTENT,
        images=[("images", ("large.png", b"x" * (1024 * 1024 + 1), "image/png"))],
    )
    assert too_large.status_code == 413
    assert too_large.json()["error"]["code"] == "IMAGE_TOO_LARGE"

    assert _uploaded_files() == []
    with SessionLocal() as db:
        assert db.scalar(select(func.count(Ticket.id))) == 0
        assert db.scalar(select(func.count(TicketImage.id))) == 0


def test_commit_failure_cleans_uploaded_files_and_rows(
    register_student, seeded_units, monkeypatch
):
    student = register_student()

    def failing_commit(self):
        raise RuntimeError("simulated commit failure")

    monkeypatch.setattr(Session, "commit", failing_commit)
    with TestClient(app, raise_server_exceptions=False) as failing_client:
        response = failing_client.post(
            "/api/v1/tickets",
            headers=student["headers"],
            data={"unit_id": str(seeded_units["hqglzx"].id), "content": CONTENT},
            files=_image_files(1),
        )
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"

    with SessionLocal() as db:
        assert db.scalar(select(func.count(Ticket.id))) == 0
        assert db.scalar(select(func.count(TicketImage.id))) == 0
        assert db.scalar(select(func.count(TicketEvent.id))) == 0
    assert _uploaded_files() == []


def test_public_detail_hides_identity_from_other_student(
    client, register_student, seeded_units, create_ticket
):
    owner = register_student()
    viewer = register_student()
    created = create_ticket(
        owner["headers"],
        seeded_units["hqglzx"].id,
        content=CONTENT,
        contact_phone="13912345678",
        images=_image_files(1),
    )
    ticket_id = created.json()["ticket"]["id"]
    image_id = created.json()["images"][0]["id"]

    listing = client.get("/api/v1/tickets", headers=viewer["headers"])
    assert listing.status_code == 200
    item = listing.json()["items"][0]
    assert set(item) == {
        "id",
        "public_no",
        "unit",
        "content_excerpt",
        "status",
        "image_count",
        "created_at",
        "updated_at",
    }
    assert item["image_count"] == 1

    detail = client.get(f"/api/v1/tickets/{ticket_id}", headers=viewer["headers"])
    assert detail.status_code == 200
    body = detail.json()
    assert body["ticket"]["contact_phone"] is None
    assert body["ticket"]["content"] == CONTENT
    assert body["student"] is None
    assert len(body["images"]) == 1
    assert body["events"][0]["event_type"] == "submit"

    image = client.get(f"/api/v1/tickets/{ticket_id}/images/{image_id}", headers=viewer["headers"])
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/png"
    assert image.headers["content-disposition"] == "inline"
    assert image.content == PNG_BYTES + b"0"

    owner_detail = client.get(f"/api/v1/tickets/{ticket_id}", headers=owner["headers"])
    assert owner_detail.json()["ticket"]["contact_phone"] == "13912345678"
    assert owner_detail.json()["student"] == {
        "student_no": "20210001",
        "display_name": "测试学生",
    }

    viewer_mine = client.get("/api/v1/tickets/mine", headers=viewer["headers"])
    assert viewer_mine.json()["total"] == 0
    owner_mine = client.get("/api/v1/tickets/mine", headers=owner["headers"])
    assert owner_mine.json()["total"] == 1
    assert owner_mine.json()["items"][0]["last_event_at"]

    unauthenticated = client.get(f"/api/v1/tickets/{ticket_id}")
    assert unauthenticated.status_code == 401
    unauthenticated_image = client.get(f"/api/v1/tickets/{ticket_id}/images/{image_id}")
    assert unauthenticated_image.status_code == 401

    missing = client.get("/api/v1/tickets/999999", headers=viewer["headers"])
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "TICKET_NOT_FOUND"


def test_non_public_ticket_is_visible_only_to_owner(
    client, register_student, seeded_units, create_ticket
):
    owner = register_student()
    viewer = register_student()
    created = create_ticket(owner["headers"], seeded_units["hqglzx"].id, content=CONTENT)
    ticket_id = created.json()["ticket"]["id"]

    with SessionLocal() as db:
        ticket = db.scalar(select(Ticket).where(Ticket.id == ticket_id))
        ticket.is_public = False
        db.commit()

    viewer_list = client.get("/api/v1/tickets", headers=viewer["headers"])
    assert viewer_list.json()["total"] == 0
    viewer_detail = client.get(f"/api/v1/tickets/{ticket_id}", headers=viewer["headers"])
    assert viewer_detail.status_code == 404

    owner_list = client.get("/api/v1/tickets", headers=owner["headers"])
    assert owner_list.json()["total"] == 1
    owner_detail = client.get(f"/api/v1/tickets/{ticket_id}", headers=owner["headers"])
    assert owner_detail.status_code == 200


def test_public_list_filters_sorts_and_paginates(
    client, register_student, seeded_units, create_ticket
):
    first = register_student()
    second = register_student()
    create_ticket(
        first["headers"],
        seeded_units["hqglzx"].id,
        content="关于食堂饭菜价格的咨询，希望尽快回复。",
        images=_image_files(1),
    )
    create_ticket(
        first["headers"],
        seeded_units["hqglzx"].id,
        content="关于图书馆借阅时间的咨询，希望尽快回复。",
    )
    create_ticket(
        first["headers"],
        seeded_units["tyxy"].id,
        content="关于体育场馆开放时间的咨询，希望尽快回复。",
    )
    create_ticket(
        second["headers"],
        seeded_units["hqglzx"].id,
        content="关于宿舍维修报修的咨询，希望尽快回复。",
    )

    latest = client.get("/api/v1/tickets", headers=second["headers"])
    assert latest.status_code == 200
    body = latest.json()
    assert body["total"] == 4
    assert body["page"] == 1
    assert body["page_size"] == 20
    assert [item["id"] for item in body["items"]] == [4, 3, 2, 1]
    assert body["items"][0]["image_count"] == 0

    oldest = client.get(
        "/api/v1/tickets",
        params={"sort": "oldest"},
        headers=second["headers"],
    )
    assert [item["id"] for item in oldest.json()["items"]] == [1, 2, 3, 4]

    by_unit = client.get(
        "/api/v1/tickets",
        params={"unit_id": seeded_units["hqglzx"].id},
        headers=second["headers"],
    )
    assert by_unit.json()["total"] == 3
    assert {item["id"] for item in by_unit.json()["items"]} == {1, 2, 4}

    by_keyword = client.get(
        "/api/v1/tickets",
        params={"keyword": "食堂"},
        headers=second["headers"],
    )
    assert by_keyword.json()["total"] == 1
    assert by_keyword.json()["items"][0]["id"] == 1
    assert by_keyword.json()["items"][0]["image_count"] == 1

    by_status = client.get(
        "/api/v1/tickets",
        params={"status": "submitted"},
        headers=second["headers"],
    )
    assert by_status.json()["total"] == 4

    page_one = client.get(
        "/api/v1/tickets",
        params={"page": 1, "page_size": 2},
        headers=second["headers"],
    )
    page_two = client.get(
        "/api/v1/tickets",
        params={"page": 2, "page_size": 2},
        headers=second["headers"],
    )
    assert page_one.json()["total"] == 4
    assert len(page_one.json()["items"]) == 2
    assert len(page_two.json()["items"]) == 2
    assert {item["id"] for item in page_one.json()["items"]} == {4, 3}
    assert {item["id"] for item in page_two.json()["items"]} == {2, 1}

    assert (
        client.get("/api/v1/tickets", params={"page_size": 51}, headers=second["headers"]).status_code
        == 422
    )
    assert (
        client.get("/api/v1/tickets", params={"status": "unknown"}, headers=second["headers"]).status_code
        == 422
    )
    assert (
        client.get("/api/v1/tickets", params={"sort": "random"}, headers=second["headers"]).status_code
        == 422
    )


def test_excerpt_is_capped_at_120_characters(
    client, register_student, seeded_units, create_ticket
):
    student = register_student()
    content = "这是一个很长的咨询问题正文。" * 20
    create_ticket(student["headers"], seeded_units["hqglzx"].id, content=content)
    listing = client.get("/api/v1/tickets", headers=student["headers"])
    assert len(listing.json()["items"][0]["content_excerpt"]) == 120


def test_image_must_belong_to_requested_ticket(
    client, register_student, seeded_units, create_ticket
):
    student = register_student()
    first = create_ticket(
        student["headers"], seeded_units["hqglzx"].id, content=CONTENT, images=_image_files(1)
    )
    second = create_ticket(student["headers"], seeded_units["hqglzx"].id, content=CONTENT)
    other_ticket_id = second.json()["ticket"]["id"]
    image_id = first.json()["images"][0]["id"]
    response = client.get(
        f"/api/v1/tickets/{other_ticket_id}/images/{image_id}", headers=student["headers"]
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "TICKET_NOT_FOUND"


def test_student_only_endpoints_reject_staff_and_staff_only_reject_students(
    client, register_student, staff_factory, login, seeded_units, create_ticket
):
    student = register_student()
    staff_factory()
    staff_headers = login("hqglzx", "StaffPass123")

    staff_create = create_ticket(staff_headers, seeded_units["hqglzx"].id, content=CONTENT)
    assert staff_create.status_code == 403
    assert staff_create.json()["error"]["code"] == "FORBIDDEN_ROLE"

    staff_mine = client.get("/api/v1/tickets/mine", headers=staff_headers)
    assert staff_mine.status_code == 403

    student_staff_list = client.get("/api/v1/staff/tickets", headers=student["headers"])
    assert student_staff_list.status_code == 403
    created = create_ticket(student["headers"], seeded_units["hqglzx"].id, content=CONTENT)
    ticket_id = created.json()["ticket"]["id"]
    student_event = client.post(
        f"/api/v1/staff/tickets/{ticket_id}/events",
        headers=student["headers"],
        json={"event_type": "accept"},
    )
    assert student_event.status_code == 403
