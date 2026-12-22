import gzip
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from gateway_service.config import Settings
from gateway_service.main import create_app

IDENTITY = "http://identity"
CONSULTATION = "http://consultation"
KNOWLEDGE = "http://knowledge"


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "identity_base_url": IDENTITY,
        "consultation_base_url": CONSULTATION,
        "knowledge_base_url": KNOWLEDGE,
        "upstream_timeout_seconds": 5,
        "max_request_mb": 1,
        "cors_origins": "http://localhost:5173",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


class Recorder:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []

    def transport(self, handler=None) -> httpx.MockTransport:
        def default(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            if request.url.path == "/healthz":
                return httpx.Response(200, json={"status": "ok"})
            return httpx.Response(
                200,
                content=json.dumps({"upstream": request.url.host, "path": request.url.path}).encode(),
                headers={"content-type": "application/json"},
            )

        return httpx.MockTransport(handler or default)


def build_client(recorder: Recorder, **settings_overrides):
    app = create_app(settings=make_settings(**settings_overrides), transport=recorder.transport())
    return TestClient(app)


@pytest.fixture
def recorder() -> Recorder:
    return Recorder()


def test_routes_each_prefix_to_the_owning_service(recorder: Recorder):
    with build_client(recorder) as client:
        cases = {
            "/api/v1/auth/login": "identity",
            "/api/v1/units": "identity",
            "/api/v1/tickets/mine": "consultation",
            "/api/v1/tickets/1": "consultation",
            "/api/v1/staff/tickets/1/events": "consultation",
            "/api/v1/knowledge/qa?page=2": "knowledge",
            "/api/v1/knowledge/stats": "knowledge",
        }
        for path, expected_host in cases.items():
            response = client.get(path)
            assert response.status_code == 200, path
            assert response.json()["upstream"] == expected_host, path

    assert [request.url.host for request in recorder.requests] == [
        "identity",
        "identity",
        "consultation",
        "consultation",
        "consultation",
        "knowledge",
        "knowledge",
    ]


def test_forwards_method_query_body_and_headers(recorder: Recorder):
    with build_client(recorder) as client:
        response = client.post(
            "/api/v1/knowledge/qa?page=2&sort=oldest",
            content=b'{"hello": "world"}',
            headers={
                "Authorization": "Bearer token-123",
                "Content-Type": "application/json",
                "X-Custom": "value",
            },
        )
    assert response.status_code == 200
    forwarded = recorder.requests[0]
    assert forwarded.method == "POST"
    assert forwarded.url.path == "/api/v1/knowledge/qa"
    assert forwarded.url.query == b"page=2&sort=oldest"
    assert forwarded.content == b'{"hello": "world"}'
    assert forwarded.headers["authorization"] == "Bearer token-123"
    assert forwarded.headers["x-custom"] == "value"
    assert forwarded.headers["x-forwarded-for"]
    # The client's Host header is dropped; httpx sets it to the upstream host again.
    assert forwarded.headers["host"] == "knowledge"


def test_origin_is_not_forwarded_and_cors_is_answered_once(recorder: Recorder):
    def handler(request: httpx.Request) -> httpx.Response:
        recorder.requests.append(request)
        return httpx.Response(
            200,
            json={"ok": True},
            headers={
                "access-control-allow-origin": "http://evil.example",
                "access-control-allow-credentials": "true",
            },
        )

    app = create_app(settings=make_settings(), transport=recorder.transport(handler))
    with TestClient(app) as client:
        response = client.get(
            "/api/v1/tickets", headers={"Origin": "http://localhost:5173"}
        )
    assert response.status_code == 200
    assert "origin" not in {name.lower() for name in recorder.requests[0].headers}
    cors_headers = [
        value
        for name, value in response.headers.multi_items()
        if name.lower() == "access-control-allow-origin"
    ]
    assert cors_headers == ["http://localhost:5173"]


def test_cors_preflight_is_answered_by_gateway(recorder: Recorder):
    with build_client(recorder) as client:
        response = client.options(
            "/api/v1/tickets",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization,content-type",
            },
        )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert recorder.requests == []


def test_error_envelope_and_auth_headers_pass_through(recorder: Recorder):
    payload = {"error": {"code": "UNAUTHENTICATED", "message": "请先登录", "details": {}}}

    def handler(request: httpx.Request) -> httpx.Response:
        recorder.requests.append(request)
        return httpx.Response(
            401, json=payload, headers={"WWW-Authenticate": "Bearer"}
        )

    app = create_app(settings=make_settings(), transport=recorder.transport(handler))
    with TestClient(app) as client:
        response = client.get("/api/v1/tickets")
    assert response.status_code == 401
    assert response.json() == payload
    assert response.headers["www-authenticate"] == "Bearer"


def test_upstream_connection_error_becomes_503_envelope(recorder: Recorder):
    def handler(request: httpx.Request) -> httpx.Response:
        recorder.requests.append(request)
        raise httpx.ConnectError("connection refused", request=request)

    app = create_app(settings=make_settings(), transport=recorder.transport(handler))
    with TestClient(app) as client:
        response = client.get("/api/v1/tickets")
    assert response.status_code == 503
    assert response.json() == {
        "error": {
            "code": "SERVICE_UNAVAILABLE",
            "message": "依赖服务暂不可用，请稍后重试",
            "details": {},
        }
    }


def test_upstream_timeout_becomes_503_envelope(recorder: Recorder):
    def handler(request: httpx.Request) -> httpx.Response:
        recorder.requests.append(request)
        raise httpx.ReadTimeout("too slow", request=request)

    app = create_app(settings=make_settings(), transport=recorder.transport(handler))
    with TestClient(app) as client:
        response = client.get("/api/v1/knowledge/qa")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SERVICE_UNAVAILABLE"


def test_oversized_request_body_is_rejected_without_calling_upstream(recorder: Recorder):
    with build_client(recorder, max_request_mb=1) as client:
        response = client.post("/api/v1/tickets", content=b"x" * (1024 * 1024 + 1))
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"
    assert recorder.requests == []


def test_internal_paths_are_not_reachable_through_the_gateway(recorder: Recorder):
    with build_client(recorder) as client:
        for path in (
            "/internal/users:batch",
            "/internal/units:batch",
            "/api/v1/internal/users:batch",
        ):
            response = client.post(path, json={"ids": [1]})
            assert response.status_code == 404, path
            assert response.json()["error"]["code"] == "NOT_FOUND"
    assert recorder.requests == []


def test_gzip_responses_are_decoded_and_reencoded_by_gateway(recorder: Recorder):
    body = json.dumps({"items": []}).encode()

    def handler(request: httpx.Request) -> httpx.Response:
        recorder.requests.append(request)
        return httpx.Response(
            200,
            content=gzip.compress(body),
            headers={"content-type": "application/json", "content-encoding": "gzip"},
        )

    app = create_app(settings=make_settings(), transport=recorder.transport(handler))
    with TestClient(app) as client:
        response = client.get("/api/v1/knowledge/qa")
    assert response.status_code == 200
    assert response.content == body
    assert "content-encoding" not in {name.lower() for name in response.headers}
    assert int(response.headers["content-length"]) == len(body)


def test_binary_upload_and_download_are_forwarded_intact(recorder: Recorder):
    payload = b"\x89PNG\r\n\x1a\nbinary-image"

    def handler(request: httpx.Request) -> httpx.Response:
        recorder.requests.append(request)
        if request.method == "POST":
            return httpx.Response(201, json={"ok": True})
        return httpx.Response(
            200, content=payload, headers={"content-type": "image/png", "content-disposition": "inline"}
        )

    app = create_app(settings=make_settings(), transport=recorder.transport(handler))
    with TestClient(app) as client:
        upload = client.post(
            "/api/v1/tickets",
            files={"images": ("a.png", b"raw-bytes", "image/png")},
            data={"unit_id": "1", "content": "x" * 10},
        )
        assert upload.status_code == 201
        download = client.get("/api/v1/tickets/1/images/1")
    assert download.status_code == 200
    assert download.content == payload
    assert download.headers["content-type"] == "image/png"
    assert b"raw-bytes" in recorder.requests[0].content


def test_healthz_aggregates_upstream_status(recorder: Recorder):
    with build_client(recorder) as client:
        response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {
        "service": "gateway",
        "status": "ok",
        "upstreams": {"identity": "ok", "consultation": "ok", "knowledge": "ok"},
    }

    def failing_healthz(request: httpx.Request) -> httpx.Response:
        recorder.requests.append(request)
        if request.url.host == "knowledge":
            raise httpx.ConnectError("down", request=request)
        return httpx.Response(200, json={"status": "ok"})

    app = create_app(settings=make_settings(), transport=recorder.transport(failing_healthz))
    with TestClient(app) as client:
        degraded = client.get("/healthz")
    assert degraded.status_code == 503
    assert degraded.json()["status"] == "unavailable"
    assert degraded.json()["upstreams"] == {
        "identity": "ok",
        "consultation": "ok",
        "knowledge": "unavailable",
    }


def test_gateway_exposes_its_own_openapi_without_internal_routes(recorder: Recorder):
    with build_client(recorder) as client:
        schema = client.get("/openapi.json").json()
    assert not any(path.startswith("/api/v1") for path in schema["paths"])
    assert "/healthz" not in schema["paths"]
