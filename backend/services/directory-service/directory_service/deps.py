"""FastAPI 依赖：数据库会话、当前用户、管理员与内部令牌。

目录的管理动作除校验角色外，还用身份服务的内部投影复核“账号仍启用且仍是管理员”，
这样停用账号后旧令牌在目录服务上立即失效，不依赖短 TTL。
"""

from collections.abc import Iterator
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from directory_service.config import get_settings
from directory_service.db import get_database
from se_course_common.db import session_dependency
from se_course_common.errors import AppError, ErrorCode
from se_course_common.internal import InternalClient, internal_token_dependency
from se_course_common.security import CurrentUser, require_roles


def get_session() -> Iterator[Session]:
    yield from session_dependency(get_database())()


@lru_cache
def identity_client() -> InternalClient:
    settings = get_settings()
    return InternalClient(
        base_url=settings.identity_base_url,
        internal_token=settings.internal_token,
        service_label="身份服务",
    )


def close_identity_client() -> None:
    if identity_client.cache_info().currsize:
        identity_client().close()
        identity_client.cache_clear()


SessionDep = Annotated[Session, Depends(get_session)]
CurrentUserDep = Annotated[
    CurrentUser, Depends(require_roles(secret_getter=lambda: get_settings().jwt_secret))
]
AdminDep = Annotated[
    CurrentUser,
    Depends(require_roles("admin", secret_getter=lambda: get_settings().jwt_secret)),
]
InternalDep = Annotated[
    None, Depends(internal_token_dependency(lambda: get_settings().internal_token))
]


def _checked_admin(current: AdminDep) -> CurrentUser:
    projection = identity_client().request(
        "GET", f"/internal/users/{current.id}/projection", expected_status=(200, 404)
    )
    if (
        not isinstance(projection, dict)
        or projection.get("code")
        or projection.get("role") != "admin"
        or not projection.get("is_active")
    ):
        raise AppError(ErrorCode.FORBIDDEN, "账号已被停用或不再具备管理员权限")
    return current


AdminActorDep = Annotated[CurrentUser, Depends(_checked_admin)]
