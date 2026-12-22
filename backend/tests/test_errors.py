"""错误码与错误信封的契约测试。"""

import pytest

from se_course_common.errors import (
    DEFAULT_MESSAGE,
    ERROR_STATUS,
    AppError,
    ErrorCode,
    error_body,
)


def test_every_error_code_has_status_and_default_message() -> None:
    for code in ErrorCode:
        assert code in ERROR_STATUS, code
        assert code in DEFAULT_MESSAGE, code
        assert 400 <= ERROR_STATUS[code] <= 599


def test_error_body_is_flat_and_omits_empty_field_errors() -> None:
    body = error_body(ErrorCode.NOT_FOUND, "接口不存在", request_id="abc123")
    assert body == {"code": "NOT_FOUND", "message": "接口不存在", "request_id": "abc123"}
    assert "field_errors" not in body


def test_error_body_includes_field_errors_when_present() -> None:
    body = error_body(
        ErrorCode.VALIDATION_FAILED,
        "请求参数校验失败",
        request_id="abc123",
        field_errors={"page_size": "小于等于 100"},
    )
    assert body["field_errors"] == {"page_size": "小于等于 100"}


def test_app_error_uses_mapped_status_and_default_message() -> None:
    error = AppError(ErrorCode.FORBIDDEN_ROLE)
    assert error.status_code == 403
    assert error.message == DEFAULT_MESSAGE[ErrorCode.FORBIDDEN_ROLE]
    assert error.field_errors == {}


def test_app_error_copies_field_errors() -> None:
    source = {"title": "不能为空"}
    error = AppError(ErrorCode.VALIDATION_FAILED, "标题不合法", field_errors=source)
    source["title"] = "被改动"
    assert error.field_errors == {"title": "不能为空"}
    assert error.status_code == 422


def test_app_error_rejects_unmapped_code() -> None:
    with pytest.raises(ValueError):
        AppError("NOT_A_REAL_CODE")  # type: ignore[arg-type]


def test_idempotency_conflict_is_409() -> None:
    assert AppError(ErrorCode.IDEMPOTENCY_CONFLICT).status_code == 409
    assert AppError(ErrorCode.IDEMPOTENCY_KEY_INVALID).status_code == 400
