"""FastAPI 应用工厂：统一错误信封、``request_id``、CORS 与健康检查。

六个业务服务与网关都用 ``create_service_app`` 建立应用，保证无论由哪个服务应答，
错误体与请求 ID 的行为一致（需求规格 §5.1）。
"""

import logging
from collections.abc import Callable, Sequence

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from se_course_common.errors import (
    DEFAULT_MESSAGE,
    ERROR_STATUS,
    AppError,
    ErrorCode,
    error_body,
)
from se_course_common.logging_setup import configure_logging
from se_course_common.request_context import (
    REQUEST_ID_HEADER,
    get_request_id,
    new_request_id,
    set_request_id,
)

logger = logging.getLogger(__name__)

MAX_REQUEST_ID_LENGTH = 128


def error_response(
    status_code: int,
    code: ErrorCode | str,
    message: str,
    *,
    field_errors: dict[str, str] | None = None,
) -> JSONResponse:
    headers = {REQUEST_ID_HEADER: get_request_id()}
    if status_code == 401:
        headers["WWW-Authenticate"] = "Bearer"
    return JSONResponse(
        status_code=status_code,
        content=error_body(code, message, request_id=get_request_id(), field_errors=field_errors),
        headers=headers,
    )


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
) -> FastAPI:
    """建立带统一契约的 FastAPI 应用。

    ``health_checks`` 是 ``(名称, 检查函数)`` 序列：``/healthz`` 会逐个执行真实检查
    （业务服务传入数据库连通检查，网关传入各上游探测），任一失败返回 503 与错误信封，
    而不是谎报健康。
    """

    configure_logging(service_name, log_level)
    # 接口层不做斜杠重定向：路径写错直接 404，避免客户端在 307 后落到别的路由。
    app = FastAPI(title=title, version=version, lifespan=lifespan, redirect_slashes=False)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=[REQUEST_ID_HEADER],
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
        response = await call_next(request)
        response.headers[REQUEST_ID_HEADER] = request_id
        return response

    @app.get("/healthz", tags=["平台"], summary="就绪与依赖检查")
    async def healthz() -> JSONResponse:
        checks: dict[str, str] = {}
        failed: list[str] = []
        for name, check in health_checks:
            try:
                check()
                checks[name] = "ok"
            except AppError as exc:
                # 业务级检查（如网关探测上游）自带可读原因，保留它便于定位。
                logger.warning("健康检查项 %s 失败：%s", name, exc.message)
                checks[name] = "failed"
                failed.append(f"{name}（{exc.message}）")
            except Exception:  # noqa: BLE001 - 健康检查必须把任何失败转成 503
                logger.exception("健康检查项 %s 失败", name)
                checks[name] = "failed"
                failed.append(name)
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

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return error_response(
            exc.status_code, exc.code, exc.message, field_errors=exc.field_errors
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
        return error_response(exc.status_code, code, message)

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("处理 %s %s 时发生未预期错误", request.method, request.url.path)
        return error_response(500, ErrorCode.INTERNAL_ERROR, DEFAULT_MESSAGE[ErrorCode.INTERNAL_ERROR])

    return app


__all__ = ["create_service_app", "error_response", "validation_field_errors", "ERROR_STATUS"]
