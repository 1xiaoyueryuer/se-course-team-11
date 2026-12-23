"""认证与授权工具：密码哈希、访问令牌、角色依赖。

访问令牌为 HS256 JWT，载荷含 ``sub``（用户 ID）、``role``、``unit_id``、``ver``（令牌版本）、
``iat``／``exp``。各服务本地校验签名与有效期（短 TTL）；令牌版本由 identity 在登录／刷新时
校验以实现停用即时生效，其他服务不查库。
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Annotated

import bcrypt
import jwt
from fastapi import Header

from se_course_common.errors import AppError, ErrorCode

JWT_ALGORITHM = "HS256"
ROLES = ("student", "staff", "admin")


@dataclass(frozen=True)
class CurrentUser:
    id: int
    role: str
    unit_id: int | None
    token_version: int


def hash_password(password: str, *, rounds: int = 12) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=rounds)).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except (ValueError, TypeError):
        return False


def create_access_token(
    *,
    user_id: int,
    role: str,
    unit_id: int | None,
    token_version: int,
    secret: str,
    ttl_minutes: int,
) -> str:
    if role not in ROLES:
        raise ValueError(f"未知角色：{role}")
    issued_at = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "role": role,
        "unit_id": unit_id,
        "ver": token_version,
        "iat": issued_at,
        "exp": issued_at + timedelta(minutes=ttl_minutes),
    }
    return jwt.encode(payload, secret, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str, *, secret: str) -> CurrentUser:
    try:
        payload = jwt.decode(token, secret, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise AppError(ErrorCode.UNAUTHENTICATED, "登录已过期，请重新登录") from exc
    except jwt.InvalidTokenError as exc:
        raise AppError(ErrorCode.UNAUTHENTICATED, "登录状态无效，请重新登录") from exc

    subject = payload.get("sub")
    role = payload.get("role")
    if not subject or role not in ROLES:
        raise AppError(ErrorCode.UNAUTHENTICATED, "登录状态无效，请重新登录")
    try:
        user_id = int(subject)
        token_version = int(payload.get("ver", 0))
    except (TypeError, ValueError) as exc:
        raise AppError(ErrorCode.UNAUTHENTICATED, "登录状态无效，请重新登录") from exc
    unit_id = payload.get("unit_id")
    return CurrentUser(
        id=user_id,
        role=role,
        unit_id=int(unit_id) if unit_id is not None else None,
        token_version=token_version,
    )


def bearer_token(authorization: str | None) -> str:
    if not authorization:
        raise AppError(ErrorCode.UNAUTHENTICATED)
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise AppError(ErrorCode.UNAUTHENTICATED, "登录状态无效，请重新登录")
    return token.strip()


def require_roles(
    *allowed_roles: str, secret_getter: Callable[[], str]
) -> Callable[[str | None], CurrentUser]:
    """生成 FastAPI 依赖：校验令牌并限定角色（不传角色表示只要求已登录）。"""

    def dependency(
        authorization: Annotated[str | None, Header()] = None,
    ) -> CurrentUser:
        user = decode_access_token(bearer_token(authorization), secret=secret_getter())
        if allowed_roles and user.role not in allowed_roles:
            raise AppError(ErrorCode.FORBIDDEN_ROLE)
        return user

    return dependency
