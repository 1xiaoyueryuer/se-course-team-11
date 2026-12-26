"""网关应用：路由、粗粒度鉴权、限流、追踪、负载均衡/熔断与健康聚合。"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager, suppress

import httpx
from fastapi import FastAPI, Request
from starlette.background import BackgroundTask
from starlette.responses import StreamingResponse

from gateway.auth import authorize_request
from gateway.config import HOP_BY_HOP_HEADERS, UPSTREAM_NAMES, get_settings, resolve_domain
from gateway.monitoring import UpstreamMonitor
from gateway.rate_limit import SlidingWindowLimiter
from se_course_common.errors import AppError, ErrorCode
from se_course_common.request_context import REQUEST_ID_HEADER, get_request_id
from se_course_common.resilience import EndpointPool
from se_course_common.tracing import TRACEPARENT_HEADER, outbound_span
from se_course_common.web import create_service_app, error_response

logger = logging.getLogger(__name__)

SERVICE_NAME = "gateway"
VERSION = "0.2.0"

# 不带请求体的方法；其余方法按 max_request_bytes 限制大小。
BODYLESS_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

# 上游响应中由本层重算或不应外传的首部。
STRIPPED_RESPONSE_HEADERS = HOP_BY_HOP_HEADERS | {"content-length", "content-encoding"}


def create_app() -> FastAPI:
    settings = get_settings()
    upstream_pools = {
        name: EndpointPool(
            settings.upstream_endpoints[name],
            failure_threshold=settings.upstream_failure_threshold,
            recovery_seconds=settings.upstream_recovery_seconds,
        )
        for name in UPSTREAM_NAMES
    }
    general_limiter = SlidingWindowLimiter(window_seconds=settings.rate_limit_window_seconds)
    login_limiter = SlidingWindowLimiter(window_seconds=settings.rate_limit_window_seconds)

    def upstream_statuses() -> dict[str, str]:
        """逐个服务检查端点；同一服务任一实例健康即视为健康。"""

        results: dict[str, str] = {}
        for name in UPSTREAM_NAMES:
            details: list[str] = []
            healthy = False
            for base_url in settings.upstream_endpoints[name]:
                try:
                    response = httpx.get(
                        base_url + "/healthz",
                        timeout=settings.health_timeout_seconds,
                        trust_env=False,
                    )
                    if response.status_code == 200:
                        healthy = True
                        break
                    details.append(str(response.status_code))
                except httpx.HTTPError:
                    details.append("unreachable")
            if healthy:
                results[name] = "ok"
            else:
                results[name] = "/".join(details) if details else "unavailable"
        return results

    def probe_upstreams() -> None:
        statuses = upstream_statuses()
        unreachable = [
            name if detail == "unreachable" else f"{name}({detail})"
            for name, detail in statuses.items()
            if detail != "ok"
        ]
        if unreachable:
            raise AppError(ErrorCode.SERVICE_UNAVAILABLE, "上游不可用：" + "、".join(unreachable))

    async def send_alert(payload: dict) -> None:
        if not settings.alert_webhook_url:
            return
        try:
            async with httpx.AsyncClient(timeout=settings.alert_timeout_seconds) as client:
                response = await client.post(settings.alert_webhook_url, json=payload)
            if response.status_code >= 400:
                logger.warning("上游告警 webhook 返回 %s", response.status_code)
        except httpx.HTTPError as exc:
            logger.warning("上游告警 webhook 发送失败：%s", exc.__class__.__name__)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.client = httpx.AsyncClient(
            timeout=httpx.Timeout(settings.upstream_timeout_seconds, connect=5.0),
            follow_redirects=False,
            trust_env=False,
        )
        monitor_task: asyncio.Task | None = None
        if settings.monitor_interval_seconds > 0:
            monitor = UpstreamMonitor(
                probe=upstream_statuses,
                on_state=lambda name, healthy: app.state.metrics.set_gauge(
                    "se_course_upstream_up",
                    labels={"upstream": name},
                    value=1.0 if healthy else 0.0,
                ),
                on_alert=send_alert,
                failure_threshold=settings.alert_consecutive_failures,
            )
            app.state.monitor = monitor
            monitor_task = asyncio.create_task(monitor.run(settings.monitor_interval_seconds))
        try:
            yield
        finally:
            if monitor_task is not None:
                monitor_task.cancel()
                with suppress(asyncio.CancelledError):
                    await monitor_task
            await app.state.client.aclose()
            app.state.client = None

    app = create_service_app(
        service_name=SERVICE_NAME,
        title="校园事务咨询与智能问答系统 API 网关",
        version=VERSION,
        cors_origins=settings.cors_origin_list,
        log_level=settings.log_level,
        lifespan=lifespan,
        health_checks=[],
        degraded_health_checks=[("upstreams", probe_upstreams)],
    )
    app.state.client = None
    app.state.upstream_pools = upstream_pools
    app.state.rate_limiters = {"general": general_limiter, "login": login_limiter}

    def pass_through(
        upstream_response: httpx.Response, stream, *, close_upstream: bool
    ) -> StreamingResponse:
        headers = {
            key: value
            for key, value in upstream_response.headers.items()
            if key.lower() not in STRIPPED_RESPONSE_HEADERS
        }
        headers[REQUEST_ID_HEADER] = get_request_id()
        return StreamingResponse(
            stream,
            status_code=upstream_response.status_code,
            headers=headers,
            media_type=upstream_response.headers.get("content-type"),
            background=BackgroundTask(upstream_response.aclose) if close_upstream else None,
        )

    def client_ip(request: Request) -> str:
        forwarded = request.headers.get("x-forwarded-for", "").strip()
        if forwarded:
            return forwarded.split(",")[0].strip()
        return request.client.host if request.client else "unknown"

    def enforce_rate(limiter: SlidingWindowLimiter, key: str, limit: int, message: str) -> None:
        allowed, retry_after = limiter.check(key, limit)
        if not allowed:
            raise AppError(
                ErrorCode.RATE_LIMITED,
                message,
                headers={"Retry-After": str(retry_after)},
            )

    @app.post("/internal/alerts", include_in_schema=False)
    async def receive_alerts(request: Request):
        """接收 Alertmanager webhook：只写结构化日志并计数，不暴露给前端代理。"""

        try:
            payload = await request.json()
        except Exception:
            return error_response(
                422, ErrorCode.VALIDATION_FAILED, "告警载荷格式不正确"
            )
        alerts = payload.get("alerts", []) if isinstance(payload, dict) else []
        if not isinstance(alerts, list):
            alerts = []
        for alert in alerts:
            if not isinstance(alert, dict):
                continue
            labels = alert.get("labels") if isinstance(alert.get("labels"), dict) else {}
            status = str(alert.get("status", "firing"))
            severity = str(labels.get("severity", "unknown"))
            alertname = str(labels.get("alertname", "unknown"))
            app.state.metrics.inc_counter(
                "se_course_alerts_received_total",
                labels={"severity": severity, "status": status},
            )
            log = logger.error if status == "firing" else logger.info
            log(
                "收到 Alertmanager 告警：%s severity=%s status=%s",
                alertname,
                severity,
                status,
            )
        return {"status": "ok", "received": len(alerts)}

    @app.api_route(
        "/api/v1/{rest:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
        tags=["代理"],
        summary="按域名前缀转发到对应业务服务",
    )
    async def proxy(rest: str, request: Request):
        path = f"/api/v1/{rest}"
        domain = resolve_domain(path)
        if domain is None:
            raise AppError(ErrorCode.NOT_FOUND, "接口不存在")

        ip = client_ip(request)
        if request.method.upper() == "POST" and path == "/api/v1/auth/login":
            enforce_rate(
                login_limiter,
                f"ip:{ip}",
                settings.login_rate_limit_per_minute,
                "登录请求过于频繁，请稍后重试",
            )

        body = b""
        if request.method not in BODYLESS_METHODS:
            body = await request.body()
            if len(body) > settings.max_request_bytes:
                raise AppError(
                    ErrorCode.PAYLOAD_TOO_LARGE,
                    f"请求体超过 {settings.max_request_mb} MB 限制",
                )

        # 粗粒度鉴权在网关完成；业务服务继续按对象归属和实时账号状态做最终授权。
        actor = authorize_request(
            method=request.method,
            path=path,
            authorization=request.headers.get("authorization"),
            secret=settings.jwt_secret,
        )
        if request.method.upper() != "OPTIONS":
            enforce_rate(
                general_limiter,
                f"user:{actor.id}" if actor is not None else f"ip:{ip}",
                settings.rate_limit_per_minute,
                "请求过于频繁，请稍后重试",
            )

        selected = upstream_pools[domain].next()
        if selected is None:
            raise AppError(ErrorCode.SERVICE_UNAVAILABLE, "服务暂时不可用，请稍后重试")
        endpoint, breaker = selected
        url = endpoint.rstrip("/") + path
        headers = {
            key: value
            for key, value in request.headers.items()
            if key.lower() not in HOP_BY_HOP_HEADERS and key.lower() != "host"
        }
        headers[REQUEST_ID_HEADER] = get_request_id()
        headers["X-Forwarded-Proto"] = request.url.scheme
        incoming_forwarded = request.headers.get("x-forwarded-for", "").strip()
        if incoming_forwarded and request.client is not None:
            headers["X-Forwarded-For"] = f"{incoming_forwarded}, {request.client.host}"
        elif incoming_forwarded:
            headers["X-Forwarded-For"] = incoming_forwarded
        elif request.client is not None:
            headers["X-Forwarded-For"] = request.client.host

        span_name = f"proxy {domain}"
        span_attributes = {
            "http.request.method": request.method,
            "upstream": domain,
            "server.address": endpoint,
        }
        client: httpx.AsyncClient | None = app.state.client
        if client is None:
            # 未经过 lifespan（例如直接构造应用的单测）时的兜底：一次性客户端。
            async with httpx.AsyncClient(
                timeout=settings.upstream_timeout_seconds,
                follow_redirects=False,
                trust_env=False,
            ) as temp:
                with outbound_span(span_name, span_attributes) as (span_ctx, span_result):
                    headers[TRACEPARENT_HEADER] = span_ctx.traceparent()
                    try:
                        response = await temp.request(
                            request.method,
                            url,
                            params=request.query_params,
                            content=body,
                            headers=headers,
                        )
                    except httpx.HTTPError as exc:
                        span_result["error"] = True
                        breaker.record_failure()
                        logger.warning("上游 %s 调用失败：%s", domain, exc.__class__.__name__)
                        return error_response(
                            503, ErrorCode.SERVICE_UNAVAILABLE, "服务暂时不可用，请稍后重试"
                        )
                    span_result["status_code"] = response.status_code
                    if response.status_code >= 500:
                        breaker.record_failure()
                    else:
                        breaker.record_success()
                    payload = await response.aread()
                    return pass_through(response, iter([payload]), close_upstream=False)

        with outbound_span(span_name, span_attributes) as (span_ctx, span_result):
            headers[TRACEPARENT_HEADER] = span_ctx.traceparent()
            upstream_request = client.build_request(
                request.method,
                url,
                params=request.query_params,
                content=body,
                headers=headers,
            )
            try:
                upstream_response = await client.send(upstream_request, stream=True)
            except httpx.HTTPError as exc:
                span_result["error"] = True
                breaker.record_failure()
                logger.warning("上游 %s 调用失败：%s", domain, exc.__class__.__name__)
                return error_response(
                    503, ErrorCode.SERVICE_UNAVAILABLE, "服务暂时不可用，请稍后重试"
                )
            span_result["status_code"] = upstream_response.status_code
            if upstream_response.status_code >= 500:
                breaker.record_failure()
            else:
                breaker.record_success()
            return pass_through(
                upstream_response,
                upstream_response.aiter_raw(),
                close_upstream=True,
            )

    return app


app = create_app()
