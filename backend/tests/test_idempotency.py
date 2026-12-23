"""幂等键格式与指纹测试（存取语义在真实数据库的集成测试中验证）。"""

import pytest

from se_course_common.errors import AppError, ErrorCode
from se_course_common.idempotency import (
    MAX_KEY_LENGTH,
    MIN_KEY_LENGTH,
    fingerprint,
    parse_idempotency_key,
)


def test_absent_key_means_no_idempotency_protection() -> None:
    assert parse_idempotency_key(None) is None
    assert parse_idempotency_key("   ") is None


def test_valid_key_is_trimmed() -> None:
    assert parse_idempotency_key("  abcdefgh12345678  ") == "abcdefgh12345678"


def test_minimum_length_key_is_accepted() -> None:
    key = "a" * MIN_KEY_LENGTH
    assert parse_idempotency_key(key) == key


def test_maximum_length_key_is_accepted() -> None:
    key = "b" * MAX_KEY_LENGTH
    assert parse_idempotency_key(key) == key


@pytest.mark.parametrize("key", ["short", "c" * (MAX_KEY_LENGTH + 1), "has space here", "中文键值-12345678", "tab\tkey-1234"])
def test_invalid_keys_report_field_error(key: str) -> None:
    with pytest.raises(AppError) as excinfo:
        parse_idempotency_key(key)
    assert excinfo.value.code is ErrorCode.IDEMPOTENCY_KEY_INVALID
    assert excinfo.value.status_code == 400
    assert "Idempotency-Key" in excinfo.value.field_errors


def test_fingerprint_is_stable_and_key_order_independent() -> None:
    first = fingerprint({"b": 2, "a": 1})
    second = fingerprint({"a": 1, "b": 2})
    assert first == second
    assert len(first) == 64


def test_fingerprint_changes_with_content() -> None:
    assert fingerprint({"a": 1}) != fingerprint({"a": 2})
