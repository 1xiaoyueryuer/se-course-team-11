from identity_service.db import SessionLocal
from identity_service.models import Unit


def auth_headers(client):
    client.post(
        "/api/v1/auth/register",
        json={
            "student_no": "20210001",
            "phone": "13800000000",
            "password": "Password123",
        },
    )
    login = client.post(
        "/api/v1/auth/login", json={"username": "20210001", "password": "Password123"}
    )
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_unit_catalog_has_58_sorted_units(client):
    headers = auth_headers(client)
    response = client.get("/api/v1/units", headers=headers)
    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 58
    assert [item["unit_type"] for item in items[:32]] == ["department"] * 32
    assert [item["unit_type"] for item in items[32:]] == ["college"] * 26
    assert items[0] == {
        "id": items[0]["id"],
        "code": "hqglzx",
        "name": "后勤管理服务中心",
        "unit_type": "department",
        "description": "后勤服务统筹管理（食堂、住宿、维修水电、物业等具体服务见对应单位）",
    }
    assert items[31]["code"] == "fxjc"
    assert items[32]["code"] == "tyxy"
    assert items[-1]["code"] == "tmgcxy"
    assert len({item["code"] for item in items}) == 58


def test_unit_catalog_filters_by_type(client):
    headers = auth_headers(client)
    departments = client.get("/api/v1/units", params={"unit_type": "department"}, headers=headers)
    colleges = client.get("/api/v1/units", params={"unit_type": "college"}, headers=headers)
    assert departments.status_code == colleges.status_code == 200
    assert len(departments.json()["items"]) == 32
    assert len(colleges.json()["items"]) == 26
    assert all(item["unit_type"] == "department" for item in departments.json()["items"])
    assert all(item["unit_type"] == "college" for item in colleges.json()["items"])


def test_inactive_unit_is_hidden(client):
    headers = auth_headers(client)
    with SessionLocal() as db:
        unit = db.query(Unit).filter(Unit.code == "tyxy").one()
        unit.is_active = False
        db.commit()

    response = client.get("/api/v1/units", headers=headers)
    assert response.status_code == 200
    assert len(response.json()["items"]) == 57
    assert "tyxy" not in {item["code"] for item in response.json()["items"]}

    colleges = client.get("/api/v1/units", params={"unit_type": "college"}, headers=headers)
    assert len(colleges.json()["items"]) == 25


def test_unit_catalog_requires_login_and_valid_type(client):
    unauthenticated = client.get("/api/v1/units")
    assert unauthenticated.status_code == 401
    assert unauthenticated.json()["error"]["code"] == "UNAUTHENTICATED"

    headers = auth_headers(client)
    invalid = client.get("/api/v1/units", params={"unit_type": "school"}, headers=headers)
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "VALIDATION_FAILED"


def test_staff_can_read_unit_catalog(client, staff_factory):
    staff_factory()
    login = client.post(
        "/api/v1/auth/login", json={"username": "hqglzx", "password": "StaffPass123"}
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    response = client.get("/api/v1/units", headers=headers)
    assert response.status_code == 200
    assert len(response.json()["items"]) == 58
