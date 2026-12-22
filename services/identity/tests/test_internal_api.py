from identity_service.config import get_settings
from identity_service.db import SessionLocal
from identity_service.models import Unit, User

TOKEN = get_settings().internal_token
HEADERS = {"X-Internal-Token": TOKEN}


def test_internal_endpoints_reject_missing_or_wrong_token(client):
    missing = client.post("/internal/units:batch", json={"ids": [1]})
    assert missing.status_code == 401
    assert missing.json()["error"]["code"] == "INTERNAL_UNAUTHORIZED"

    wrong = client.post(
        "/internal/units:batch", json={"ids": [1]}, headers={"X-Internal-Token": "nope"}
    )
    assert wrong.status_code == 401
    assert wrong.json()["error"]["code"] == "INTERNAL_UNAUTHORIZED"


def test_internal_unit_batch_returns_only_requested_ids(client, seeded_units):
    first = seeded_units["hqglzx"]
    second = seeded_units["jwc"]
    response = client.post(
        "/internal/units:batch",
        json={"ids": [first.id, second.id, 999999]},
        headers=HEADERS,
    )
    assert response.status_code == 200
    items = response.json()["items"]
    assert {item["id"] for item in items} == {first.id, second.id}
    assert {item["code"] for item in items} == {"hqglzx", "jwc"}
    assert all(item["is_active"] is True for item in items)


def test_internal_user_batch_hides_password_only(client, register_student):
    register_student(student_no="20219011", phone="13900000011", display_name="内部测试")
    response = client.post(
        "/internal/users:batch",
        json={"ids": [1, 999999]},
        headers=HEADERS,
    )
    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 1
    item = items[0]
    assert item["username"] == "20219011"
    assert item["display_name"] == "内部测试"
    assert item["role"] == "student"
    # The calling service needs the owner's own phone for the default contact
    # phone; the password hash must never leave the identity service.
    assert item["phone"] == "13900000011"
    assert "password_hash" not in item


def test_internal_batch_validates_id_payload(client):
    empty = client.post("/internal/units:batch", json={"ids": []}, headers=HEADERS)
    assert empty.status_code == 422
    assert empty.json()["error"]["code"] == "VALIDATION_FAILED"

    negative = client.post("/internal/units:batch", json={"ids": [-1]}, headers=HEADERS)
    assert negative.status_code == 422

    too_many = client.post(
        "/internal/units:batch", json={"ids": list(range(1, 202))}, headers=HEADERS
    )
    assert too_many.status_code == 422


def test_internal_endpoints_do_not_leak_in_openapi(client):
    schema = client.get("/openapi.json").json()
    assert not any(path.startswith("/internal") for path in schema["paths"])


def test_healthz_reports_database(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"service": "identity", "status": "ok", "database": "ok"}
