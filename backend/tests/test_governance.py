"""服务治理单元测试：限流、熔断、负载均衡、追踪、指标与告警。"""

import asyncio
import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

from gateway.monitoring import UpstreamMonitor
from gateway.rate_limit import SlidingWindowLimiter
from se_course_common.metrics import MetricsRegistry
from se_course_common.resilience import CircuitBreaker, EndpointPool, parse_base_urls
from se_course_common.tracing import (
    TRACEPARENT_HEADER,
    TRACE_ID_HEADER,
    SpanRecord,
    build_otlp_payload,
    build_trace_context,
    get_trace_context,
    outbound_traceparent,
    parse_traceparent,
    record_span,
    reset_trace_context,
    set_trace_context,
)
from se_course_common.web import create_service_app


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_sliding_window_rate_limiter_blocks_and_recovers() -> None:
    clock = FakeClock()
    limiter = SlidingWindowLimiter(window_seconds=60, clock=clock)
    assert limiter.check("ip:1", 2) == (True, 0)
    clock.advance(10)
    assert limiter.check("ip:1", 2) == (True, 0)
    assert limiter.check("ip:1", 2) == (False, 50)
    clock.advance(51)
    assert limiter.check("ip:1", 2) == (True, 0)
    # 另一个 key 独立计数；limit=0 关闭。
    assert limiter.check("ip:2", 2) == (True, 0)
    assert limiter.check("ip:1", 0) == (True, 0)


def test_circuit_breaker_opens_half_opens_and_closes() -> None:
    clock = FakeClock()
    breaker = CircuitBreaker(failure_threshold=2, recovery_seconds=10, clock=clock)
    assert breaker.state == "closed" and breaker.allow()
    breaker.record_failure()
    assert breaker.state == "closed"
    breaker.record_failure()
    assert breaker.state == "open" and not breaker.allow()
    clock.advance(10)
    assert breaker.allow() is True and breaker.state == "half_open"
    # 半开状态只允许一个探测请求。
    assert breaker.allow() is False
    breaker.record_success()
    assert breaker.state == "closed" and breaker.allow() is True
    # 半开探测失败重新打开。
    breaker.record_failure()
    breaker.record_failure()
    clock.advance(10)
    assert breaker.allow() is True
    breaker.record_failure()
    assert breaker.state == "open"


def test_endpoint_pool_round_robins_and_skips_open_endpoints() -> None:
    clock = FakeClock()
    pool = EndpointPool(
        ("http://a:8001", "http://b:8001"),
        failure_threshold=1,
        recovery_seconds=5,
        clock=clock,
    )
    assert pool.next()[0] == "http://a:8001"
    assert pool.next()[0] == "http://b:8001"
    selected = pool.next()
    assert selected[0] == "http://a:8001"
    selected[1].record_failure()
    # a 已熔断，轮询应跳过它选择 b。
    assert pool.next()[0] == "http://b:8001"
    # b 也熔断时返回 None。
    pool.next()[1].record_failure()
    assert pool.next() is None
    clock.advance(5)
    assert pool.next() is not None
    assert parse_base_urls("http://a:1/, http://b:1,http://a:1") == (
        "http://a:1",
        "http://b:1",
    )


def test_traceparent_parsing_and_child_span() -> None:
    trace_id = "4bf92f3577b34da6a3ce929d0e0e4736"
    parent = "00ac3b8c4f5c7d9a"
    parsed = parse_traceparent(f"00-{trace_id}-{parent}-01")
    assert parsed == (trace_id, parent, "01")
    assert parse_traceparent("bad") is None
    assert parse_traceparent("00-" + "0" * 32 + "-" + parent + "-01") is None

    context = build_trace_context(f"00-{trace_id}-{parent}-01")
    assert context.trace_id == trace_id
    assert context.parent_span_id == parent
    assert context.span_id != parent
    token = set_trace_context(context)
    try:
        child = outbound_traceparent()
        assert child.startswith(f"00-{trace_id}-")
        assert child != context.traceparent()
        assert get_trace_context() is context
    finally:
        reset_trace_context(token)
    assert get_trace_context() is None


def test_metrics_registry_exposes_prometheus_text() -> None:
    registry = MetricsRegistry("gateway")
    registry.observe_request(
        method="GET", route="/api/v1/units", status_code=200, duration_seconds=0.02
    )
    registry.set_gauge("se_course_upstream_up", labels={"upstream": "identity"}, value=1)
    registry.inc_counter(
        "se_course_alerts_received_total", labels={"severity": "warning", "status": "firing"}
    )
    registry.add_collector(
        lambda target: target.set_gauge(
            "se_course_test_gauge", labels={"kind": "unit"}, value=2
        )
    )
    text = registry.render_prometheus()
    assert 'se_course_http_requests_total{service="gateway",method="GET",route="/api/v1/units",status="200"} 1' in text
    assert 'se_course_upstream_up{service="gateway",upstream="identity"} 1' in text
    assert 'se_course_alerts_received_total{service="gateway",severity="warning",status="firing"} 1' in text
    assert 'se_course_test_gauge{service="gateway",kind="unit"} 2' in text
    assert "se_course_process_uptime_seconds" in text
    assert "se_course_http_request_duration_seconds_bucket" in text


def test_otlp_payload_encodes_trace_and_attributes() -> None:
    context = build_trace_context("00-4bf92f3577b34da6a3ce929d0e0e4736-00ac3b8c4f5c7d9a-01")
    span = record_span(
        trace_context=context,
        name="GET /api/v1/units",
        kind="SERVER",
        start_ns=100,
        end_ns=200,
        attributes={"http.response.status_code": 200, "http.route": "/api/v1/units"},
    )
    assert isinstance(span, SpanRecord)
    payload = build_otlp_payload("directory", [span])
    resource = payload["resourceSpans"][0]["resource"]["attributes"][0]
    assert resource == {"key": "service.name", "value": {"stringValue": "directory"}}
    encoded = payload["resourceSpans"][0]["scopeSpans"][0]["spans"][0]
    assert encoded["traceId"] == context.trace_id
    assert encoded["spanId"] == context.span_id
    assert encoded["parentSpanId"] == context.parent_span_id
    assert encoded["kind"] == 2
    assert encoded["status"] == {"code": 1}
    attributes = {item["key"]: item["value"] for item in encoded["attributes"]}
    assert attributes["http.response.status_code"] == {"intValue": "200"}


def test_web_app_trace_header_metrics_and_degraded_health() -> None:
    def broken() -> None:
        raise RuntimeError("可选依赖故障")

    app: FastAPI = create_service_app(
        service_name="governance-test",
        title="治理契约测试",
        cors_origins=["http://localhost:5173"],
        degraded_health_checks=[("upstreams", broken)],
    )

    @app.get("/api/v1/ping")
    def ping() -> dict:
        return {"ok": True}

    client = TestClient(app, raise_server_exceptions=False)
    trace_id = "4bf92f3577b34da6a3ce929d0e0e4736"
    response = client.get(
        "/api/v1/ping",
        headers={TRACEPARENT_HEADER: f"00-{trace_id}-00ac3b8c4f5c7d9a-01"},
    )
    assert response.status_code == 200
    assert response.headers[TRACE_ID_HEADER] == trace_id

    health = client.get("/healthz")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert "degraded" in health.json()["checks"]["upstreams"]
    ready = client.get("/readyz")
    assert ready.status_code == 503
    assert ready.json()["code"] == "SERVICE_UNAVAILABLE"

    metrics = client.get("/metrics")
    assert metrics.status_code == 200
    assert 'se_course_http_requests_total{service="governance-test"' in metrics.text


def test_upstream_monitor_alerts_once_on_down_and_recovery() -> None:
    statuses = {"ai": "unreachable"}
    alerts: list[dict] = []
    states: list[tuple[str, bool]] = []

    async def on_alert(payload: dict) -> None:
        alerts.append(payload)

    monitor = UpstreamMonitor(
        probe=lambda: dict(statuses),
        on_state=lambda name, healthy: states.append((name, healthy)),
        on_alert=on_alert,
        failure_threshold=2,
    )

    async def run() -> None:
        await monitor.check_once()
        assert alerts == []
        await monitor.check_once()
        assert [item["status"] for item in alerts] == ["unhealthy"]
        await monitor.check_once()
        assert len(alerts) == 1
        statuses["ai"] = "ok"
        await monitor.check_once()
        assert [item["status"] for item in alerts] == ["unhealthy", "recovered"]
        assert ("ai", False) in states and ("ai", True) in states
        assert json.dumps(alerts[0], ensure_ascii=False)

    asyncio.run(run())


def test_gateway_login_rate_limit_returns_429_with_retry_after(monkeypatch) -> None:
    from gateway.config import get_settings

    get_settings.cache_clear()
    monkeypatch.setenv("JWT_SECRET", "governance-test-secret-at-least-32-chars")
    monkeypatch.setenv("GATEWAY_LOGIN_RATE_LIMIT_PER_MINUTE", "1")
    monkeypatch.setenv("MONITOR_INTERVAL_SECONDS", "0")
    for name in ("IDENTITY", "DIRECTORY", "CONSULTATION", "NOTIFICATION", "ANALYTICS", "AI"):
        monkeypatch.setenv(f"{name}_BASE_URL", "http://127.0.0.1:9")
    try:
        import gateway.main as gateway_main

        app = gateway_main.create_app()
        with TestClient(app) as client:
            first = client.post(
                "/api/v1/auth/login", json={"username": "someone", "password": "password123"}
            )
            assert first.status_code == 503  # 首次转发到不可达上游
            second = client.post(
                "/api/v1/auth/login", json={"username": "other", "password": "password123"}
            )
            assert second.status_code == 429
            assert second.json()["code"] == "RATE_LIMITED"
            assert int(second.headers["Retry-After"]) >= 1
    finally:
        get_settings.cache_clear()
