"""日志脱敏测试：手机号、学号／身份证、令牌与口令不得进入日志。"""

import json
import logging

from se_course_common.logging_setup import JsonFormatter, RedactionFilter, redact
from se_course_common.request_context import set_request_id


def test_mobile_number_is_masked() -> None:
    assert "13800138000" not in redact("联系人 13800138000 提交了咨询")
    assert "<手机号" in redact("联系人 13800138000 提交了咨询")


def test_student_number_and_id_card_are_masked() -> None:
    text = "学号 202112345678901 身份证 330203199901011234"
    masked = redact(text)
    assert "202112345678901" not in masked
    assert "330203199901011234" not in masked


def test_bearer_token_and_secret_assignments_are_masked() -> None:
    masked = redact("Authorization: Bearer abcdefghijklmnop token=xyz password: p@ssw0rd")
    assert "abcdefghijklmnop" not in masked
    assert "xyz" not in masked
    assert "p@ssw0rd" not in masked


def test_short_numbers_are_not_masked() -> None:
    assert redact("工单 42 已办结") == "工单 42 已办结"


def test_log_record_is_redacted_and_carries_request_id() -> None:
    set_request_id("req-redaction-test")
    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="用户 %s 使用 13800138000 登录",
        args=("张三",),
        exc_info=None,
    )
    assert RedactionFilter().filter(record) is True
    payload = json.loads(JsonFormatter("identity").format(record))
    assert payload["request_id"] == "req-redaction-test"
    assert payload["service"] == "identity"
    assert "13800138000" not in payload["message"]
    set_request_id("")
