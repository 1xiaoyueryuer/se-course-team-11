from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from identity_service.config import get_settings
from identity_service.db import get_db
from identity_service.models import User
from se_course_common.errors import AppError, ErrorCode
from se_course_common.security import decode_access_token

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None:
        raise AppError(ErrorCode.UNAUTHENTICATED, "请先登录")
    payload = decode_access_token(credentials.credentials, secret=get_settings().jwt_secret)
    try:
        user_id = int(payload["sub"])
    except (TypeError, ValueError) as exc:
        raise AppError(ErrorCode.UNAUTHENTICATED, "登录状态无效，请重新登录") from exc
    user = db.get(User, user_id)
    if user is None:
        raise AppError(ErrorCode.UNAUTHENTICATED, "登录状态已失效，请重新登录")
    if not user.is_active:
        raise AppError(ErrorCode.ACCOUNT_DISABLED, "账号已被停用")
    return user


def require_staff(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role != "staff" or current_user.unit_id is None:
        raise AppError(ErrorCode.FORBIDDEN_ROLE, "当前账号角色无权执行此操作")
    return current_user
