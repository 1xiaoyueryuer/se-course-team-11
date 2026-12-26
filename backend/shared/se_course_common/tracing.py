"""轻量分布式链路追踪：W3C ``traceparent``＋OTLP/HTTP JSON 导出。

没有配置 ``OTEL_EXPORTER_OTLP_ENDPOINT`` 时只写日志与响应头；配置后由后台线程批量
POST 到 OTLP/HTTP 端点（如 Jaeger all-in-one 的 ``:4318/v1/traces``），不阻塞业务请求。
"""

import atexit
import json
import logging
import os
import queue
import threading
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar, Token
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

import httpx

logger = logging.getLogger(__name__)

TRACEPARENT_HEADER = "traceparent"
TRACE_ID_HEADER = "X-Trace-Id"
_ZERO_TRACE = "0" * 32
_ZERO_SPAN = "0" * 16

SpanKind = str  # "SERVER" | "CLIENT"


@dataclass(frozen=True)
class TraceContext:
    trace_id: str
    span_id: str
    parent_span_id: str | None = None
    flags: str = "01"

    def traceparent(self) -> str:
        return f"00-{self.trace_id}-{self.span_id}-{self.flags}"

    def child(self) -> "TraceContext":
        return TraceContext(
            trace_id=self.trace_id,
            span_id=new_span_id(),
            parent_span_id=self.span_id,
            flags=self.flags,
        )


@dataclass(frozen=True)
class SpanRecord:
    trace_id: str
    span_id: str
    parent_span_id: str | None
    name: str
    kind: SpanKind
    start_ns: int
    end_ns: int
    attributes: dict[str, Any] = field(default_factory=dict)
    error: bool = False


_trace_context: ContextVar[TraceContext | None] = ContextVar(
    "se_course_trace_context", default=None
)
_service_name = "unknown"
_exporter: "_OtlpExporter | None" = None


def new_trace_id() -> str:
    return uuid4().hex


def new_span_id() -> str:
    return uuid4().hex[:16]


def parse_traceparent(value: str | None) -> tuple[str, str, str] | None:
    """解析 ``00-<trace_id>-<span_id>-<flags>``；非法值返回 None 并由调用方新建链路。"""

    if not value:
        return None
    parts = value.strip().lower().split("-")
    if len(parts) != 4 or parts[0] != "00":
        return None
    trace_id, parent_span_id, flags = parts[1], parts[2], parts[3]
    if (
        len(trace_id) != 32
        or len(parent_span_id) != 16
        or len(flags) != 2
        or trace_id == _ZERO_TRACE
        or parent_span_id == _ZERO_SPAN
    ):
        return None
    if not all(ch in "0123456789abcdef" for ch in trace_id + parent_span_id + flags):
        return None
    try:
        int(flags, 16)
    except ValueError:
        return None
    return trace_id, parent_span_id, flags


def build_trace_context(incoming_traceparent: str | None) -> TraceContext:
    """基于入站 ``traceparent`` 生成当前服务的子 span；缺失或无效时新建链路。"""

    parsed = parse_traceparent(incoming_traceparent)
    if parsed is None:
        return TraceContext(trace_id=new_trace_id(), span_id=new_span_id())
    trace_id, parent_span_id, flags = parsed
    return TraceContext(
        trace_id=trace_id,
        span_id=new_span_id(),
        parent_span_id=parent_span_id,
        flags=flags,
    )


def set_trace_context(context: TraceContext | None) -> Token:
    return _trace_context.set(context)


def reset_trace_context(token: Token) -> None:
    _trace_context.reset(token)


def get_trace_context() -> TraceContext | None:
    return _trace_context.get()


def get_trace_id() -> str:
    context = get_trace_context()
    return context.trace_id if context is not None else ""


def outbound_traceparent() -> str:
    """为出站调用生成子 span 的 ``traceparent``；当前无上下文时新建链路。"""

    current = get_trace_context()
    child = current.child() if current is not None else build_trace_context(None)
    return child.traceparent()


def _encode_attribute(key: str, value: Any) -> dict[str, Any]:
    if isinstance(value, bool):
        return {"key": key, "value": {"boolValue": value}}
    if isinstance(value, int):
        return {"key": key, "value": {"intValue": str(value)}}
    if isinstance(value, float):
        return {"key": key, "value": {"doubleValue": value}}
    return {"key": key, "value": {"stringValue": str(value)}}


def build_otlp_payload(service_name: str, spans: Sequence[SpanRecord]) -> dict[str, Any]:
    """把内部 span 列表编码为 OTLP/HTTP JSON（Collector / Jaeger 均可接收）。"""

    encoded: list[dict[str, Any]] = []
    for span in spans:
        item: dict[str, Any] = {
            "traceId": span.trace_id,
            "spanId": span.span_id,
            "name": span.name,
            "kind": 3 if span.kind == "CLIENT" else 2,
            "startTimeUnixNano": str(span.start_ns),
            "endTimeUnixNano": str(span.end_ns),
            "attributes": [
                _encode_attribute(key, value) for key, value in sorted(span.attributes.items())
            ],
            "status": {"code": 2 if span.error else 1},
        }
        if span.parent_span_id:
            item["parentSpanId"] = span.parent_span_id
        encoded.append(item)
    return {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [
                        {"key": "service.name", "value": {"stringValue": service_name}}
                    ]
                },
                "scopeSpans": [
                    {"scope": {"name": "se-course-common"}, "spans": encoded}
                ],
            }
        ]
    }


class _OtlpExporter:
    def __init__(self, endpoint: str, service_name: str) -> None:
        self._endpoint = endpoint.rstrip("/") + "/v1/traces"
        self._service_name = service_name
        self._queue: queue.Queue[SpanRecord] = queue.Queue(maxsize=2048)
        self._thread = threading.Thread(
            target=self._run, name="se-course-otlp-exporter", daemon=True
        )
        self._thread.start()
        atexit.register(self.flush)

    def submit(self, span: SpanRecord) -> None:
        try:
            self._queue.put_nowait(span)
        except queue.Full:
            logger.debug("OTLP 导出队列已满，丢弃 span")

    def flush(self) -> None:
        pending: list[SpanRecord] = []
        while True:
            try:
                pending.append(self._queue.get_nowait())
            except queue.Empty:
                break
        if pending:
            self._send(pending)

    def _send(self, spans: list[SpanRecord]) -> None:
        payload = build_otlp_payload(self._service_name, spans)
        try:
            with httpx.Client(timeout=2.0, trust_env=False) as client:
                response = client.post(self._endpoint, json=payload)
            if response.status_code >= 400:
                logger.debug("OTLP 导出返回 %s", response.status_code)
        except httpx.HTTPError as exc:
            logger.debug("OTLP 导出失败：%s", exc.__class__.__name__)

    def _run(self) -> None:
        while True:
            batch = [self._queue.get()]
            deadline = time.monotonic() + 0.5
            while len(batch) < 50 and time.monotonic() < deadline:
                try:
                    batch.append(self._queue.get(timeout=max(0.0, deadline - time.monotonic())))
                except queue.Empty:
                    break
            self._send(batch)


def configure_tracing(service_name: str, *, endpoint: str | None = None) -> None:
    """设置当前进程服务名；配置了 OTLP 端点时启用后台批量导出。"""

    global _service_name, _exporter
    _service_name = service_name
    resolved = endpoint if endpoint is not None else os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "")
    if resolved and _exporter is None:
        _exporter = _OtlpExporter(resolved, service_name)


def record_span(
    *,
    trace_context: TraceContext,
    name: str,
    kind: SpanKind,
    start_ns: int,
    end_ns: int,
    attributes: dict[str, Any] | None = None,
    error: bool = False,
) -> SpanRecord:
    span = SpanRecord(
        trace_id=trace_context.trace_id,
        span_id=trace_context.span_id,
        parent_span_id=trace_context.parent_span_id,
        name=name,
        kind=kind,
        start_ns=start_ns,
        end_ns=end_ns,
        attributes=dict(attributes or {}),
        error=error,
    )
    if _exporter is not None:
        _exporter.submit(span)
    return span


@contextmanager
def outbound_span(
    name: str, attributes: dict[str, Any] | None = None
) -> Iterator[tuple[TraceContext, dict[str, Any]]]:
    """创建并记录出站 CLIENT span；调用方在结束前设置 ``result['status_code']``。"""

    parent = get_trace_context()
    context = parent.child() if parent is not None else build_trace_context(None)
    started = time.time_ns()
    result: dict[str, Any] = {"error": False}
    try:
        yield context, result
    except Exception:
        result["error"] = True
        raise
    finally:
        status_code = result.get("status_code")
        span_attributes = dict(attributes or {})
        if isinstance(status_code, int):
            span_attributes["http.response.status_code"] = status_code
        record_span(
            trace_context=context,
            name=name,
            kind="CLIENT",
            start_ns=started,
            end_ns=time.time_ns(),
            attributes=span_attributes,
            error=bool(result.get("error"))
            or (isinstance(status_code, int) and status_code >= 500),
        )
