"""对外契约的集成测试：错误信封、`request_id` 与网关行为（真实进程）。"""

from __future__ import annotations

import httpx

ENVELOPE_KEYS = {"code", "message", "request_id"}


def test_unknown_domain_prefix_returns_flat_envelope(platform) -> None:
    response = httpx.get(f"{platform.gateway_url}/api/v1/not-a-domain/list", timeout=10)
    assert response.status_code == 404
    body = response.json()
    assert set(body) == ENVELOPE_KEYS
    assert body["code"] == "NOT_FOUND"
    assert "field_errors" not in body


def test_gateway_root_path_is_not_the_api_root(platform) -> None:
    response = httpx.get(f"{platform.gateway_url}/api/v1", timeout=10)
    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND"


def test_request_id_is_generated_when_missing(platform) -> None:
    response = httpx.get(f"{platform.gateway_url}/api/v1/not-a-domain/list", timeout=10)
    generated = response.headers["X-Request-Id"]
    assert len(generated) == 32
    assert response.json()["request_id"] == generated


def test_request_id_from_client_is_kept(platform) -> None:
    sent = "it-contract-request-id-0001"
    response = httpx.get(
        f"{platform.gateway_url}/api/v1/not-a-domain/list",
        headers={"X-Request-Id": sent},
        timeout=10,
    )
    assert response.headers["X-Request-Id"] == sent
    assert response.json()["request_id"] == sent


def test_successful_responses_also_carry_request_id(platform) -> None:
    response = httpx.get(f"{platform.gateway_url}/healthz", timeout=20)
    assert response.status_code == 200
    assert response.headers["X-Request-Id"]


def test_error_envelope_never_leaks_internal_details(platform) -> None:
    response = httpx.get(f"{platform.gateway_url}/api/v1/not-a-domain/list", timeout=10)
    text = response.text
    for leaked in ("Traceback", "psycopg", "sqlalchemy", "SELECT ", "/app/backend"):
        assert leaked not in text, leaked


def test_oversized_request_body_is_rejected(platform) -> None:
    """网关按 MAX_REQUEST_MB 限制请求体（默认 20MB），超过时返回统一信封。"""

    oversized = b"x" * (21 * 1024 * 1024)
    response = httpx.post(
        f"{platform.gateway_url}/api/v1/consultations",
        content=oversized,
        headers={"Content-Type": "application/json"},
        timeout=60,
    )
    assert response.status_code == 413
    body = response.json()
    assert body["code"] == "PAYLOAD_TOO_LARGE"
    assert body["request_id"]
