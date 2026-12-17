from enum import Enum


class ErrorCode(str, Enum):
    UNAUTHENTICATED = "UNAUTHENTICATED"
    INVALID_CREDENTIALS = "INVALID_CREDENTIALS"
    ACCOUNT_DISABLED = "ACCOUNT_DISABLED"
    FORBIDDEN_ROLE = "FORBIDDEN_ROLE"
    USERNAME_TAKEN = "USERNAME_TAKEN"
    PHONE_TAKEN = "PHONE_TAKEN"
    VALIDATION_FAILED = "VALIDATION_FAILED"
    UNIT_NOT_FOUND = "UNIT_NOT_FOUND"
    TICKET_NOT_FOUND = "TICKET_NOT_FOUND"
    TICKET_STATUS_CONFLICT = "TICKET_STATUS_CONFLICT"
    IMAGE_TYPE_UNSUPPORTED = "IMAGE_TYPE_UNSUPPORTED"
    IMAGE_TOO_LARGE = "IMAGE_TOO_LARGE"
    IMAGE_COUNT_EXCEEDED = "IMAGE_COUNT_EXCEEDED"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    NOT_FOUND = "NOT_FOUND"
    METHOD_NOT_ALLOWED = "METHOD_NOT_ALLOWED"


ERROR_STATUS: dict[ErrorCode, int] = {
    ErrorCode.UNAUTHENTICATED: 401,
    ErrorCode.INVALID_CREDENTIALS: 401,
    ErrorCode.ACCOUNT_DISABLED: 403,
    ErrorCode.FORBIDDEN_ROLE: 403,
    ErrorCode.USERNAME_TAKEN: 409,
    ErrorCode.PHONE_TAKEN: 409,
    ErrorCode.VALIDATION_FAILED: 422,
    ErrorCode.UNIT_NOT_FOUND: 404,
    ErrorCode.TICKET_NOT_FOUND: 404,
    ErrorCode.TICKET_STATUS_CONFLICT: 409,
    ErrorCode.IMAGE_TYPE_UNSUPPORTED: 415,
    ErrorCode.IMAGE_TOO_LARGE: 413,
    ErrorCode.IMAGE_COUNT_EXCEEDED: 400,
    ErrorCode.INTERNAL_ERROR: 500,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.METHOD_NOT_ALLOWED: 405,
}


class AppError(Exception):
    def __init__(self, code: ErrorCode, message: str, details: dict | None = None):
        if code not in ERROR_STATUS:
            raise ValueError(f"Unmapped error code: {code}")
        self.code = code
        self.message = message
        self.details = details or {}
        self.status_code = ERROR_STATUS[code]
        super().__init__(message)
