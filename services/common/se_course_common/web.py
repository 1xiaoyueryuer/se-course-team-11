import logging

from fastapi import FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from se_course_common.errors import AppError, ErrorCode

logger = logging.getLogger(__name__)


def error_response(
    status_code: int, code: str, message: str, details: dict | None = None
) -> JSONResponse:
    headers = {"WWW-Authenticate": "Bearer"} if status_code == 401 else None
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message, "details": details or {}}},
        headers=headers,
    )


def validation_details(exc: RequestValidationError) -> dict[str, str]:
    details: dict[str, str] = {}
    for error in exc.errors():
        location = [str(part) for part in error.get("loc", ())]
        if location and location[0] in {"body", "query", "path", "header", "cookie"}:
            location = location[1:]
        field = ".".join(location) or "request"
        details[field] = str(error.get("msg", "参数不合法"))
    return details


def create_service_app(
    *, title: str, cors_origins: list[str], lifespan=None
) -> FastAPI:
    """Build a FastAPI app with the shared error envelope and CORS policy.

    Every service returns the same ``{"error": {...}}`` body so the gateway and
    frontend can rely on one contract regardless of which service answered.
    """
    app = FastAPI(title=title, version="0.2.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return error_response(exc.status_code, exc.code.value, exc.message, exc.details)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return error_response(
            422,
            ErrorCode.VALIDATION_FAILED.value,
            "请求参数校验失败",
            validation_details(exc),
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {
            401: ErrorCode.UNAUTHENTICATED.value,
            403: ErrorCode.FORBIDDEN_ROLE.value,
            404: ErrorCode.NOT_FOUND.value,
            405: ErrorCode.METHOD_NOT_ALLOWED.value,
            422: ErrorCode.VALIDATION_FAILED.value,
        }.get(exc.status_code, "HTTP_ERROR")
        message = {
            401: "请先登录",
            403: "无权执行此操作",
            404: "接口不存在",
            405: "请求方法不被允许",
        }.get(exc.status_code, "请求处理失败")
        return error_response(exc.status_code, code, message)

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error while serving %s %s", request.method, request.url.path)
        return error_response(500, ErrorCode.INTERNAL_ERROR.value, "服务器内部错误，请稍后重试")

    return app


def make_internal_token_dependency(expected_token: str):
    """FastAPI dependency rejecting service-to-service calls without the shared token."""

    def dependency(x_internal_token: str | None = Header(default=None, alias="X-Internal-Token")):
        import hmac

        if not x_internal_token or not hmac.compare_digest(x_internal_token, expected_token):
            raise AppError(ErrorCode.INTERNAL_UNAUTHORIZED, "内部令牌无效")
        return None

    return dependency
