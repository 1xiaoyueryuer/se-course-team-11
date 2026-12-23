"""分页契约测试：默认值、上限、越界处理与响应结构。"""

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from se_course_common.pagination import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    PageParams,
    build_page,
    page_params,
)
from se_course_common.web import create_service_app


def test_page_params_defaults_and_offsets() -> None:
    params = PageParams(page=1, page_size=DEFAULT_PAGE_SIZE)
    assert params.offset == 0
    assert params.limit == DEFAULT_PAGE_SIZE
    assert PageParams(page=3, page_size=20).offset == 40


def test_build_page_shape() -> None:
    body = build_page([{"id": 1}], PageParams(page=2, page_size=10), total=42)
    assert body == {"items": [{"id": 1}], "page": 2, "page_size": 10, "total": 42}
    assert set(body) == {"items", "page", "page_size", "total"}


@pytest.fixture
def client() -> TestClient:
    app: FastAPI = create_service_app(
        service_name="pagination-test",
        title="分页契约测试",
        cors_origins=["http://localhost:5173"],
    )

    @app.get("/api/v1/items")
    def list_items(params: PageParams = Depends(page_params)) -> dict:
        return build_page([], params, total=0)

    return TestClient(app)


def test_default_page_size_is_20(client: TestClient) -> None:
    body = client.get("/api/v1/items").json()
    assert body["page"] == 1
    assert body["page_size"] == DEFAULT_PAGE_SIZE


def test_page_size_at_limit_is_allowed(client: TestClient) -> None:
    body = client.get("/api/v1/items", params={"page_size": MAX_PAGE_SIZE}).json()
    assert body["page_size"] == MAX_PAGE_SIZE


def test_page_size_above_limit_reports_field_error(client: TestClient) -> None:
    response = client.get("/api/v1/items", params={"page_size": MAX_PAGE_SIZE + 1})
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "VALIDATION_FAILED"
    assert "page_size" in body["field_errors"]
    assert body["request_id"]


def test_page_zero_reports_field_error(client: TestClient) -> None:
    response = client.get("/api/v1/items", params={"page": 0})
    assert response.status_code == 422
    assert "page" in response.json()["field_errors"]
