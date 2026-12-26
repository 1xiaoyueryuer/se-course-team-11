"""日志配置与脱敏。

日志输出为单行 JSON，含 ``service``、``request_id``、``logger`` 等字段，便于检索。
脱敏过滤器屏蔽手机号、15—18 位长数字（学号／身份证）、``Bearer`` 令牌以及
``authorization``／``token``／``password``／``secret`` 的值；业务代码不应记录请求体。
"""

import json
import logging
import re
import sys
from datetime import datetime, timezone

from se_course_common.request_context import get_request_id
from se_course_common.tracing import get_trace_context

REDACTED = "<已脱敏>"

_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._\-]{8,}"), rf"\1 {REDACTED}"),
    (
        re.compile(r"(?i)\b(authorization|token|password|passwd|secret|api[_-]?key)\b\s*[:=]\s*\S+"),
        rf"\1={REDACTED}",
    ),
    (re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"), f"<手机号{REDACTED}>"),
    (re.compile(r"(?<!\d)\d{15,18}(?!\d)"), f"<长数字{REDACTED}>"),
)


def redact(text: str) -> str:
    """返回脱敏后的文本；同一函数用于日志与测试断言。"""

    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text


class RedactionFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(str(record.msg))
        if record.args:
            record.args = tuple(
                redact(arg) if isinstance(arg, str) else arg for arg in record.args
            )
        return True


class JsonFormatter(logging.Formatter):
    def __init__(self, service_name: str) -> None:
        super().__init__()
        self._service_name = service_name

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "time": datetime.fromtimestamp(record.created, tz=timezone.utc)
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "Z"),
            "level": record.levelname,
            "service": self._service_name,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": get_request_id(),
        }
        trace_context = get_trace_context()
        if trace_context is not None:
            payload["trace_id"] = trace_context.trace_id
            payload["span_id"] = trace_context.span_id
            if trace_context.parent_span_id is not None:
                payload["parent_span_id"] = trace_context.parent_span_id
        if record.exc_info:
            payload["exception"] = redact(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(service_name: str, level: str = "INFO") -> None:
    """配置根日志；重复调用不会叠加处理器。"""

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter(service_name))
    handler.addFilter(RedactionFilter())

    root = logging.getLogger()
    for existing in list(root.handlers):
        if getattr(existing, "_se_course_common", False):
            root.removeHandler(existing)
    handler._se_course_common = True  # type: ignore[attr-defined]
    root.addHandler(handler)
    root.setLevel(level.upper())

    # 访问日志保持开启但不含敏感字段；uvicorn 自己的格式在网关侧被统一接管。
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
