"""Consultation service behaviour when the identity service is unavailable or data is incomplete."""

from sqlalchemy import func, select

from consultation_service.db import SessionLocal
from consultation_service.models import Ticket

CONTENT = "这是一条供单位处理的完整咨询问题正文。"


def test_directory_unavailable_returns_503_envelope(
    client, register_student, fake_directory
):
    student = register_student()
    fake_directory.fail = True
    response = client.get("/api/v1/tickets", headers=student.headers)
    assert response.status_code == 503
    assert response.json()["error"] == {
        "code": "SERVICE_UNAVAILABLE",
        "message": "账号服务暂不可用，请稍后重试",
        "details": {},
    }


def test_directory_unavailable_on_create_leaves_no_rows(
    client, register_student, fake_directory, seeded_units, create_ticket
):
    student = register_student()
    fake_directory.fail = True
    response = create_ticket(student.headers, seeded_units["hqglzx"].id, content=CONTENT)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
    with SessionLocal() as db:
        assert db.scalar(select(func.count(Ticket.id))) == 0


def test_deleted_account_token_is_rejected(client, register_student, fake_directory):
    student = register_student()
    fake_directory.remove_user(student.user.id)
    response = client.get("/api/v1/tickets", headers=student.headers)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"


def test_disabled_account_is_rejected(client, register_student):
    student = register_student(is_active=False)
    response = client.get("/api/v1/tickets", headers=student.headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "ACCOUNT_DISABLED"


def test_token_signed_with_another_secret_is_rejected(client, register_student, auth_headers):
    student = register_student()
    headers = auth_headers(
        student.user, secret="another-secret-that-is-longer-than-thirty-two-characters"
    )
    response = client.get("/api/v1/tickets", headers=headers)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"


def test_expired_token_is_rejected(client, register_student, auth_headers):
    student = register_student()
    response = client.get(
        "/api/v1/tickets", headers=auth_headers(student.user, ttl_minutes=-1)
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"


def test_role_claim_in_token_does_not_grant_staff_access(
    client, register_student, auth_headers, seeded_units, create_ticket
):
    student = register_student()
    created = create_ticket(student.headers, seeded_units["hqglzx"].id, content=CONTENT)
    ticket_id = created.json()["ticket"]["id"]
    # The directory says this caller is a student; a staff-role token claim must not change that.
    forged = auth_headers(student.user, forged_role="staff", forged_unit_id=seeded_units["hqglzx"].id)
    response = client.get("/api/v1/staff/tickets", headers=forged)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN_ROLE"
    response = client.post(
        f"/api/v1/staff/tickets/{ticket_id}/events",
        headers=forged,
        json={"event_type": "accept"},
    )
    assert response.status_code == 403


def test_missing_student_in_directory_is_an_internal_error(
    client, register_student, fake_directory, auth_headers, seeded_units, create_ticket
):
    student = register_student()
    created = create_ticket(student.headers, seeded_units["hqglzx"].id, content=CONTENT)
    ticket_id = created.json()["ticket"]["id"]
    fake_directory.remove_user(student.user.id)

    owner_detail = client.get(f"/api/v1/tickets/{ticket_id}", headers=student.headers)
    assert owner_detail.status_code == 401  # caller no longer exists

    staff_headers = auth_headers(
        fake_directory.add_user(username="hqglzx", role="staff", unit_code="hqglzx")
    )
    listing = client.get("/api/v1/staff/tickets", headers=staff_headers)
    assert listing.status_code == 500
    assert listing.json()["error"]["code"] == "INTERNAL_ERROR"


def test_missing_unit_in_directory_is_an_internal_error(
    client, register_student, fake_directory, seeded_units, create_ticket
):
    student = register_student()
    unit_id = seeded_units["hqglzx"].id
    created = create_ticket(student.headers, unit_id, content=CONTENT)
    ticket_id = created.json()["ticket"]["id"]
    fake_directory.remove_unit(unit_id)

    response = client.get(f"/api/v1/tickets/{ticket_id}", headers=student.headers)
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
