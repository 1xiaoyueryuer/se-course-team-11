"""统一契约测试：`request_id`、错误信封、健康检查失败与未预期异常。"""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from se_course_common.errors import AppError, ErrorCode
from se_course_common.request_context import REQUEST_ID_HEADER, get_request_id
from se_course_common.web import create_service_app


def _build_app(*, failing_check: bool = False) -> FastAPI:
    def broken() -> None:
        raise RuntimeError("依赖故障")

    app: FastAPI = create_service_app(
        service_name="contract-test",
        title="契约测试",
        cors_origins=["http://localhost:5173"],
        health_checks=[("database", broken)] if failing_check else [],
    )

    @app.get("/api/v1/existing")
    def existing() -> dict:
        return {"request_id_seen": get_request_id()}

    @app.get("/api/v1/business-error")
    def business_error() -> dict:
        raise AppError(ErrorCode.CONFLICT, "该咨询已被认领")

    @app.get("/api/v1/field-error")
    def field_error() -> dict:
        raise AppError(
            ErrorCode.VALIDATION_FAILED, "标题不合法", field_errors={"title": "最多 100 个字符"}
        )

    @app.get("/api/v1/boom")
    def boom() -> dict:
        raise RuntimeError("内部实现细节不应外泄")

    return app


def test_supplied_request_id_is_echoed_in_header_and_body() -> None:
    client = TestClient(_build_app(), raise_server_exceptions=False)
    response = client.get("/api/v1/missing", headers={REQUEST_ID_HEADER: "it-fixed-request-id"})
    assert response.status_code == 404
    assert response.headers[REQUEST_ID_HEADER] == "it-fixed-request-id"
    assert response.json()["request_id"] == "it-fixed-request-id"


def test_request_id_is_generated_when_missing() -> None:
    client = TestClient(_build_app(), raise_server_exceptions=False)
    response = client.get("/api/v1/existing")
    generated = response.headers[REQUEST_ID_HEADER]
    assert len(generated) == 32
    assert response.json()["request_id_seen"] == generated


def test_404_uses_flat_envelope_without_field_errors() -> None:
    client = TestClient(_build_app(), raise_server_exceptions=False)
    body = client.get("/api/v1/missing").json()
    assert set(body) == {"code", "message", "request_id"}
    assert body["code"] == "NOT_FOUND"


def test_business_error_maps_to_mapped_status() -> None:
    client = TestClient(_build_app(), raise_server_exceptions=False)
    response = client.get("/api/v1/business-error")
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT"
    assert "field_errors" not in response.json()


def test_field_errors_only_appear_for_field_level_failures() -> None:
    client = TestClient(_build_app(), raise_server_exceptions=False)
    body = client.get("/api/v1/field-error").json()
    assert body["field_errors"] == {"title": "最多 100 个字符"}


def test_unexpected_exception_returns_500_without_details() -> None:
    client = TestClient(_build_app(), raise_server_exceptions=False)
    response = client.get("/api/v1/boom")
    assert response.status_code == 500
    body = response.json()
    assert body["code"] == "INTERNAL_ERROR"
    assert "内部实现细节不应外泄" not in response.text


def test_failing_health_check_returns_503() -> None:
    client = TestClient(_build_app(failing_check=True), raise_server_exceptions=False)
    response = client.get("/healthz")
    assert response.status_code == 503
    assert response.json()["code"] == "SERVICE_UNAVAILABLE"


def test_healthy_response_reports_service_and_checks() -> None:
    client = TestClient(_build_app(), raise_server_exceptions=False)
    body = client.get("/healthz").json()
    assert body["status"] == "ok"
    assert body["service"] == "contract-test"
    assert body["checks"] == {}


def test_method_not_allowed_uses_envelope() -> None:
    client = TestClient(_build_app(), raise_server_exceptions=False)
    response = client.post("/api/v1/existing")
    assert response.status_code == 405
    assert response.json()["code"] == "METHOD_NOT_ALLOWED"
