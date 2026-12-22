from functools import lru_cache

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from knowledge_service.config import get_settings
from se_course_common.errors import AppError, ErrorCode
from se_course_common.identity_client import IdentityClient, IdentityDirectory, UserRef
from se_course_common.security import decode_access_token

bearer_scheme = HTTPBearer(auto_error=False)


@lru_cache
def get_identity_client() -> IdentityClient:
    settings = get_settings()
    return IdentityClient(
        base_url=settings.identity_base_url,
        internal_token=settings.internal_token,
        timeout_seconds=settings.identity_timeout_seconds,
    )


def get_directory() -> IdentityDirectory:
    return IdentityDirectory(get_identity_client())


def get_current_account(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    directory: IdentityDirectory = Depends(get_directory),
) -> UserRef:
    """Knowledge data is readable by any active account; the account must exist in identity."""
    if credentials is None:
        raise AppError(ErrorCode.UNAUTHENTICATED, "请先登录")
    payload = decode_access_token(credentials.credentials, secret=get_settings().jwt_secret)
    try:
        user_id = int(payload["sub"])
    except (TypeError, ValueError) as exc:
        raise AppError(ErrorCode.UNAUTHENTICATED, "登录状态无效，请重新登录") from exc
    user = directory.user(user_id)
    if user is None:
        raise AppError(ErrorCode.UNAUTHENTICATED, "登录状态已失效，请重新登录")
    if not user.is_active:
        raise AppError(ErrorCode.ACCOUNT_DISABLED, "账号已被停用")
    return user
