"""内部令牌与内部调用客户端测试。"""

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from se_course_common.errors import AppError, ErrorCode
from se_course_common.internal import (
    INTERNAL_TOKEN_HEADER,
    InternalClient,
    internal_token_dependency,
)
from se_course_common.web import create_service_app

TOKEN = "unit-test-internal-token"


@pytest.fixture
def client() -> TestClient:
    app: FastAPI = create_service_app(
        service_name="internal-test",
        title="内部接口测试",
        cors_origins=["http://localhost:5173"],
    )
    require_internal = internal_token_dependency(lambda: TOKEN)

    @app.get("/internal/projection", dependencies=[Depends(require_internal)])
    def projection() -> dict:
        return {"ok": True}

    return TestClient(app)


def test_internal_endpoint_requires_token(client: TestClient) -> None:
    response = client.get("/internal/projection")
    assert response.status_code == 401
    assert response.json()["code"] == "INTERNAL_UNAUTHORIZED"


def test_internal_endpoint_rejects_wrong_token(client: TestClient) -> None:
    response = client.get("/internal/projection", headers={INTERNAL_TOKEN_HEADER: "wrong-token"})
    assert response.status_code == 401


def test_internal_endpoint_accepts_expected_token(client: TestClient) -> None:
    response = client.get("/internal/projection", headers={INTERNAL_TOKEN_HEADER: TOKEN})
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def _closed_port() -> int:
    import socket

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def test_unreachable_upstream_maps_to_service_unavailable() -> None:
    client = InternalClient(
        base_url=f"http://127.0.0.1:{_closed_port()}",
        internal_token=TOKEN,
        timeout_seconds=1.0,
        service_label="身份服务",
    )
    try:
        with pytest.raises(AppError) as excinfo:
            client.request("GET", "/internal/projection")
        assert excinfo.value.code is ErrorCode.SERVICE_UNAVAILABLE
        assert excinfo.value.status_code == 503
        assert "身份服务" in excinfo.value.message
    finally:
        client.close()
