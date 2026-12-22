"""Service boundaries: data ownership, internal APIs, cross-service auth and failure modes."""

from sqlalchemy import create_engine, text


def test_each_database_only_holds_its_own_tables(database_urls, database_tables):
    assert database_tables(database_urls["identity"]) == {"units", "users"}
    assert database_tables(database_urls["consultation"]) == {
        "tickets",
        "ticket_events",
        "ticket_images",
    }
    assert database_tables(database_urls["knowledge"]) == {
        "knowledge_qa",
        "knowledge_qa_events",
        "knowledge_qa_images",
    }


def test_consultation_stores_identity_ids_without_cross_database_foreign_keys(
    api, register_student, submit_ticket, database_urls
):
    student = register_student(student_no="20210040", phone="13700000040")
    status, units, _ = api.get("/api/v1/units", headers=student["headers"])
    assert status == 200
    unit_id = next(item["id"] for item in units["items"] if item["code"] == "hqglzx")
    status, body, _ = submit_ticket(
        student["headers"], unit_id, content="这是一条用于验证服务边界的咨询问题。"
    )
    assert status == 201, body

    engine = create_engine(database_urls["consultation"])
    try:
        with engine.connect() as connection:
            row = connection.execute(text("SELECT student_id, unit_id FROM tickets")).one()
            assert row.student_id == student["user"]["id"]
            assert row.unit_id == unit_id
            assert connection.execute(text("SELECT to_regclass('public.users')")).scalar() is None
            assert connection.execute(text("SELECT to_regclass('public.units')")).scalar() is None
    finally:
        engine.dispose()


def test_internal_api_requires_token_and_is_not_exposed_through_gateway(
    direct, api, internal_token
):
    status, body, _ = direct["identity"].post("/internal/units:batch", json={"ids": [1]})
    assert status == 401
    assert body["error"]["code"] == "INTERNAL_UNAUTHORIZED"

    status, body, _ = direct["identity"].post(
        "/internal/units:batch",
        json={"ids": [1]},
        headers={"X-Internal-Token": "wrong-token"},
    )
    assert status == 401

    status, body, _ = direct["identity"].post(
        "/internal/units:batch",
        json={"ids": [1]},
        headers={"X-Internal-Token": internal_token},
    )
    assert status == 200
    assert body["items"][0]["code"] == "hqglzx"

    for path in ("/internal/units:batch", "/api/v1/internal/units:batch"):
        status, body, _ = api.post(
            path,
            json={"ids": [1]},
            headers={"X-Internal-Token": internal_token},
        )
        assert status == 404, path
        assert body["error"]["code"] == "NOT_FOUND"

    status, body, _ = direct["consultation"].post(
        "/internal/units:batch", json={"ids": [1]}, headers={"X-Internal-Token": internal_token}
    )
    assert status == 404


def test_identity_token_is_accepted_by_other_services(api, register_student):
    student = register_student(student_no="20210041", phone="13700000041")

    status, body, _ = api.get("/api/v1/tickets", headers=student["headers"])
    assert status == 200
    assert body["items"] == []

    status, body, _ = api.get("/api/v1/knowledge/qa", headers=student["headers"])
    assert status == 200
    assert body["items"] == []

    status, body, _ = api.get(
        "/api/v1/tickets", headers={"Authorization": "Bearer not-a-token"}
    )
    assert status == 401
    assert body["error"]["code"] == "UNAUTHENTICATED"


def test_identity_outage_becomes_503_in_consultation(
    api, register_student, consultation_with_dead_identity
):
    student = register_student(student_no="20210042", phone="13700000042")
    status, body, _ = consultation_with_dead_identity.get(
        "/api/v1/tickets", headers=student["headers"]
    )
    assert status == 503
    assert body == {
        "error": {
            "code": "SERVICE_UNAVAILABLE",
            "message": "账号服务暂不可用，请稍后重试",
            "details": {},
        }
    }


def test_gateway_healthz_reports_all_services(api):
    status, body, _ = api.get("/healthz")
    assert status == 200
    assert body == {
        "service": "gateway",
        "status": "ok",
        "upstreams": {"identity": "ok", "consultation": "ok", "knowledge": "ok"},
    }


def test_gateway_owns_cors_in_front_of_real_services(api):
    status, body, headers = api.get(
        "/api/v1/units", headers={"Origin": "http://localhost:5173"}
    )
    assert status == 401
    allow_origin = [
        value
        for name, value in headers.items()
        if name.lower() == "access-control-allow-origin"
    ]
    assert allow_origin == ["http://localhost:5173"]
