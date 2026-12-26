"""错误码与错误信封。

对外错误体是扁平结构（需求规格 §5.1、架构方案 §5.1）::

    {"code": "...", "message": "...", "request_id": "...", "field_errors": {"字段": "原因"}}

``field_errors`` 只在字段级校验失败时出现；不返回堆栈、SQL、电话或学号。
"""

from enum import Enum


class ErrorCode(str, Enum):
    UNAUTHENTICATED = "UNAUTHENTICATED"
    INVALID_CREDENTIALS = "INVALID_CREDENTIALS"
    ACCOUNT_DISABLED = "ACCOUNT_DISABLED"
    FORBIDDEN_ROLE = "FORBIDDEN_ROLE"
    FORBIDDEN = "FORBIDDEN"
    VALIDATION_FAILED = "VALIDATION_FAILED"
    NOT_FOUND = "NOT_FOUND"
    METHOD_NOT_ALLOWED = "METHOD_NOT_ALLOWED"
    CONFLICT = "CONFLICT"
    IDEMPOTENCY_CONFLICT = "IDEMPOTENCY_CONFLICT"
    IDEMPOTENCY_KEY_INVALID = "IDEMPOTENCY_KEY_INVALID"
    PAYLOAD_TOO_LARGE = "PAYLOAD_TOO_LARGE"
    UNSUPPORTED_MEDIA_TYPE = "UNSUPPORTED_MEDIA_TYPE"
    RATE_LIMITED = "RATE_LIMITED"
    INTERNAL_UNAUTHORIZED = "INTERNAL_UNAUTHORIZED"
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    HTTP_ERROR = "HTTP_ERROR"


ERROR_STATUS: dict[ErrorCode, int] = {
    ErrorCode.UNAUTHENTICATED: 401,
    ErrorCode.INVALID_CREDENTIALS: 401,
    ErrorCode.ACCOUNT_DISABLED: 403,
    ErrorCode.FORBIDDEN_ROLE: 403,
    ErrorCode.FORBIDDEN: 403,
    ErrorCode.VALIDATION_FAILED: 422,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.METHOD_NOT_ALLOWED: 405,
    ErrorCode.CONFLICT: 409,
    ErrorCode.IDEMPOTENCY_CONFLICT: 409,
    ErrorCode.IDEMPOTENCY_KEY_INVALID: 400,
    ErrorCode.PAYLOAD_TOO_LARGE: 413,
    ErrorCode.UNSUPPORTED_MEDIA_TYPE: 415,
    ErrorCode.RATE_LIMITED: 429,
    ErrorCode.INTERNAL_UNAUTHORIZED: 401,
    ErrorCode.SERVICE_UNAVAILABLE: 503,
    ErrorCode.INTERNAL_ERROR: 500,
    ErrorCode.HTTP_ERROR: 500,
}

DEFAULT_MESSAGE: dict[ErrorCode, str] = {
    ErrorCode.UNAUTHENTICATED: "请先登录",
    ErrorCode.INVALID_CREDENTIALS: "账号或密码不正确",
    ErrorCode.ACCOUNT_DISABLED: "账号已停用",
    ErrorCode.FORBIDDEN_ROLE: "当前角色无权执行此操作",
    ErrorCode.FORBIDDEN: "无权执行此操作",
    ErrorCode.VALIDATION_FAILED: "请求参数校验失败",
    ErrorCode.NOT_FOUND: "请求的资源不存在",
    ErrorCode.METHOD_NOT_ALLOWED: "请求方法不被允许",
    ErrorCode.CONFLICT: "当前状态与请求冲突",
    ErrorCode.IDEMPOTENCY_CONFLICT: "同一幂等键已用于不同的请求内容",
    ErrorCode.IDEMPOTENCY_KEY_INVALID: "幂等键格式不合法",
    ErrorCode.PAYLOAD_TOO_LARGE: "请求体过大",
    ErrorCode.UNSUPPORTED_MEDIA_TYPE: "不支持的内容类型",
    ErrorCode.RATE_LIMITED: "请求过于频繁，请稍后重试",
    ErrorCode.INTERNAL_UNAUTHORIZED: "内部调用令牌无效",
    ErrorCode.SERVICE_UNAVAILABLE: "依赖服务暂不可用，请稍后重试",
    ErrorCode.INTERNAL_ERROR: "服务器内部错误，请稍后重试",
    ErrorCode.HTTP_ERROR: "请求处理失败",
}


class AppError(Exception):
    """业务错误：由服务抛出，统一转换为错误信封。"""

    def __init__(
        self,
        code: ErrorCode,
        message: str | None = None,
        *,
        field_errors: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        if code not in ERROR_STATUS:
            raise ValueError(f"未映射的错误码：{code}")
        self.code = code
        self.message = message or DEFAULT_MESSAGE.get(code, "请求处理失败")
        self.field_errors = dict(field_errors or {})
        self.status_code = ERROR_STATUS[code]
        self.headers = dict(headers or {})
        super().__init__(self.message)


def error_body(
    code: ErrorCode | str,
    message: str,
    *,
    request_id: str = "",
    field_errors: dict[str, str] | None = None,
) -> dict:
    """构造对外错误体；``field_errors`` 为空时不出现在响应里。"""

    body: dict = {
        "code": code.value if isinstance(code, ErrorCode) else code,
        "message": message,
        "request_id": request_id,
    }
    if field_errors:
        body["field_errors"] = dict(field_errors)
    return body
