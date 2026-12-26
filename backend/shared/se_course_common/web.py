"""FastAPI 应用工厂：统一错误信封、``request_id``、CORS 与健康检查。

六个业务服务与网关都用 ``create_service_app`` 建立应用，保证无论由哪个服务应答，
错误体与请求 ID 的行为一致（需求规格 §5.1）。
"""

import logging
import time
from collections.abc import Callable, Sequence

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from se_course_common.errors import (
    DEFAULT_MESSAGE,
    ERROR_STATUS,
    AppError,
    ErrorCode,
    error_body,
)
from se_course_common.logging_setup import configure_logging
from se_course_common.metrics import MetricsRegistry, RequestTimer
from se_course_common.request_context import (
    REQUEST_ID_HEADER,
    get_request_id,
    new_request_id,
    set_request_id,
)
from se_course_common.tracing import (
    TRACEPARENT_HEADER,
    TRACE_ID_HEADER,
    build_trace_context,
    configure_tracing,
    record_span,
    reset_trace_context,
    set_trace_context,
)

logger = logging.getLogger(__name__)

MAX_REQUEST_ID_LENGTH = 128


def error_response(
    status_code: int,
    code: ErrorCode | str,
    message: str,
    *,
    field_errors: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    response_headers = {REQUEST_ID_HEADER: get_request_id()}
    if status_code == 401:
        response_headers["WWW-Authenticate"] = "Bearer"
    if headers:
        response_headers.update(headers)
    return JSONResponse(
        status_code=status_code,
        content=error_body(code, message, request_id=get_request_id(), field_errors=field_errors),
        headers=response_headers,
    )


def _collect_database_metrics(registry: MetricsRegistry, database) -> None:
    """采集连接池与数据库连通性指标；失败时标记 database_up=0 而不是抛到 /metrics。"""

    pool = getattr(getattr(database, "engine", None), "pool", None)
    if pool is not None:
        def number(method_name: str) -> float:
            method = getattr(pool, method_name, None)
            try:
                return float(method()) if callable(method) else 0.0
            except Exception:  # noqa: BLE001
                return 0.0

        size = number("size")
        max_overflow = float(getattr(pool, "_max_overflow", 0) or 0)
        registry.set_gauge(
            "se_course_db_pool_connections",
            labels={"state": "checked_out"},
            value=number("checkedout"),
        )
        registry.set_gauge(
            "se_course_db_pool_connections",
            labels={"state": "checked_in"},
            value=number("checkedin"),
        )
        registry.set_gauge(
            "se_course_db_pool_connections",
            labels={"state": "size"},
            value=size,
        )
        registry.set_gauge(
            "se_course_db_pool_connections",
            labels={"state": "capacity"},
            value=size + max_overflow,
        )
    try:
        database.check()
        database_up = 1.0
    except Exception:  # noqa: BLE001 - 数据库不可用时由指标与告警体现
        database_up = 0.0
    registry.set_gauge("se_course_database_up", labels={}, value=database_up)


def validation_field_errors(exc: RequestValidationError) -> dict[str, str]:
    """把 FastAPI 的校验错误压成 ``字段 -> 原因``。"""

    field_errors: dict[str, str] = {}
    for error in exc.errors():
        location = [str(part) for part in error.get("loc", ())]
        if location and location[0] in {"body", "query", "path", "header", "cookie"}:
            location = location[1:]
        field = ".".join(location) or "request"
        field_errors[field] = str(error.get("msg", "参数不合法"))
    return field_errors


def create_service_app(
    *,
    service_name: str,
    title: str,
    cors_origins: list[str],
    version: str = "0.1.0",
    log_level: str = "INFO",
    lifespan=None,
    health_checks: Sequence[tuple[str, Callable[[], None]]] = (),
    degraded_health_checks: Sequence[tuple[str, Callable[[], None]]] = (),
    database=None,
    metric_collectors: Sequence[Callable[[MetricsRegistry], None]] = (),
) -> FastAPI:
    """建立带统一契约的 FastAPI 应用。

    ``health_checks`` 是必需的 ``(名称, 检查函数)`` 序列，失败时 ``/healthz`` 与
    ``/readyz`` 都返回 503；``degraded_health_checks`` 是可选依赖（如网关的上游探测），
    失败只标记为 degraded，不影响 ``/healthz``，但会让 ``/readyz`` 返回 503。
    """

    configure_logging(service_name, log_level)
    configure_tracing(service_name)
    # 接口层不做斜杠重定向：路径写错直接 404，避免客户端在 307 后落到别的路由。
    app = FastAPI(title=title, version=version, lifespan=lifespan, redirect_slashes=False)
    metrics = MetricsRegistry(service_name)
    app.state.metrics = metrics
    for collector in metric_collectors:
        metrics.add_collector(collector)
    if database is not None:
        metrics.add_collector(lambda registry: _collect_database_metrics(registry, database))

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=[REQUEST_ID_HEADER, TRACE_ID_HEADER],
    )

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        incoming = request.headers.get(REQUEST_ID_HEADER, "").strip()
        request_id = (
            incoming
            if incoming and len(incoming) <= MAX_REQUEST_ID_LENGTH and incoming.isprintable()
            else new_request_id()
        )
        set_request_id(request_id)
        request.state.request_id = request_id
        trace_context = build_trace_context(request.headers.get(TRACEPARENT_HEADER))
        trace_token = set_trace_context(trace_context)
        started_ns = time.time_ns()
        status_code = 500
        route_label = "unmatched"
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers[REQUEST_ID_HEADER] = request_id
            response.headers[TRACE_ID_HEADER] = trace_context.trace_id
            return response
        finally:
            route = request.scope.get("route")
            route_label = getattr(route, "path", None) or "unmatched"
            record_span(
                trace_context=trace_context,
                name=f"{request.method} {route_label}",
                kind="SERVER",
                start_ns=started_ns,
                end_ns=time.time_ns(),
                attributes={
                    "http.request.method": request.method,
                    "http.route": route_label,
                    "http.response.status_code": status_code,
                },
                error=status_code >= 500,
            )
            reset_trace_context(trace_token)

    @app.middleware("http")
    async def metrics_middleware(request: Request, call_next):
        timer = RequestTimer()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            route = request.scope.get("route")
            route_label = getattr(route, "path", None) or "unmatched"
            metrics.observe_request(
                method=request.method,
                route=route_label,
                status_code=status_code,
                duration_seconds=timer.elapsed(),
            )

    def _evaluate_checks(*, include_degraded: bool) -> tuple[dict[str, str], list[str]]:
        checks: dict[str, str] = {}
        failed: list[str] = []
        for name, check in health_checks:
            try:
                check()
                checks[name] = "ok"
            except AppError as exc:
                logger.warning("健康检查项 %s 失败：%s", name, exc.message)
                checks[name] = "failed"
                failed.append(f"{name}（{exc.message}）")
            except Exception:  # noqa: BLE001 - 健康检查必须把任何失败转成 503
                logger.exception("健康检查项 %s 失败", name)
                checks[name] = "failed"
                failed.append(name)
        for name, check in degraded_health_checks:
            try:
                check()
                checks[name] = "ok"
            except AppError as exc:
                logger.warning("可选健康检查项 %s 降级：%s", name, exc.message)
                checks[name] = f"degraded（{exc.message}）"
                if include_degraded:
                    failed.append(f"{name}（{exc.message}）")
            except Exception:  # noqa: BLE001 - 可选依赖失败不阻断存活检查
                logger.exception("可选健康检查项 %s 降级", name)
                checks[name] = "degraded"
                if include_degraded:
                    failed.append(name)
        return checks, failed

    @app.get("/healthz", tags=["平台"], summary="存活与必需依赖检查")
    async def healthz() -> JSONResponse:
        checks, failed = _evaluate_checks(include_degraded=False)
        if failed:
            return error_response(
                503,
                ErrorCode.SERVICE_UNAVAILABLE,
                "依赖检查失败：" + "、".join(failed),
                field_errors=None,
            )
        return JSONResponse(
            status_code=200,
            content={
                "status": "ok",
                "service": service_name,
                "version": version,
                "checks": checks,
            },
            headers={REQUEST_ID_HEADER: get_request_id()},
        )

    @app.get("/readyz", tags=["平台"], summary="就绪检查（含可选依赖）")
    async def readyz() -> JSONResponse:
        checks, failed = _evaluate_checks(include_degraded=True)
        if failed:
            return error_response(
                503,
                ErrorCode.SERVICE_UNAVAILABLE,
                "依赖检查失败：" + "、".join(failed),
                field_errors=None,
            )
        return JSONResponse(
            status_code=200,
            content={
                "status": "ok",
                "service": service_name,
                "version": version,
                "checks": checks,
            },
            headers={REQUEST_ID_HEADER: get_request_id()},
        )

    @app.get("/metrics", tags=["平台"], summary="Prometheus 指标")
    async def metrics_view() -> PlainTextResponse:
        return PlainTextResponse(
            metrics.render_prometheus(),
            media_type="text/plain; version=0.0.4; charset=utf-8",
            headers={REQUEST_ID_HEADER: get_request_id()},
        )

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return error_response(
            exc.status_code,
            exc.code,
            exc.message,
            field_errors=exc.field_errors,
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return error_response(
            422,
            ErrorCode.VALIDATION_FAILED,
            DEFAULT_MESSAGE[ErrorCode.VALIDATION_FAILED],
            field_errors=validation_field_errors(exc),
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        mapping = {
            401: ErrorCode.UNAUTHENTICATED,
            403: ErrorCode.FORBIDDEN,
            404: ErrorCode.NOT_FOUND,
            405: ErrorCode.METHOD_NOT_ALLOWED,
            413: ErrorCode.PAYLOAD_TOO_LARGE,
            415: ErrorCode.UNSUPPORTED_MEDIA_TYPE,
            429: ErrorCode.RATE_LIMITED,
        }
        code = mapping.get(exc.status_code, ErrorCode.HTTP_ERROR)
        message = DEFAULT_MESSAGE.get(code, "请求处理失败")
        if isinstance(exc.detail, str) and exc.detail and exc.status_code not in mapping:
            message = exc.detail
        return error_response(
            exc.status_code, code, message, headers=dict(exc.headers) if exc.headers else None
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("处理 %s %s 时发生未预期错误", request.method, request.url.path)
        return error_response(500, ErrorCode.INTERNAL_ERROR, DEFAULT_MESSAGE[ErrorCode.INTERNAL_ERROR])

    return app


__all__ = ["create_service_app", "error_response", "validation_field_errors", "ERROR_STATUS"]
