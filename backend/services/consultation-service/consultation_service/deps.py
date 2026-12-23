"""FastAPI 依赖：数据库会话、当前用户、内部令牌与身份／目录上游客户端。

咨询的写操作按角色守卫（学生／目标单位 staff／学校管理员）。为了让停用账号的旧令牌尽快失效，
管理员动作复用身份服务的内部投影复核；学生与 staff 动作依赖短 TTL 令牌，不做逐请求复核
（见 F03 文档的“限制”一节）。
"""

from collections.abc import Iterator
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from consultation_service.config import get_settings
from consultation_service.db import get_database
from se_course_common.db import session_dependency
from se_course_common.errors import AppError, ErrorCode
from se_course_common.internal import InternalClient, internal_token_dependency
from se_course_common.pagination import PageParams, page_params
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


@lru_cache
def directory_client() -> InternalClient:
    settings = get_settings()
    return InternalClient(
        base_url=settings.directory_base_url,
        internal_token=settings.internal_token,
        service_label="目录服务",
    )


def close_upstream_clients() -> None:
    if identity_client.cache_info().currsize:
        identity_client().close()
        identity_client.cache_clear()
    if directory_client.cache_info().currsize:
        directory_client().close()
        directory_client.cache_clear()


SessionDep = Annotated[Session, Depends(get_session)]
PageQuery = Annotated[PageParams, Depends(page_params)]
CurrentUserDep = Annotated[
    CurrentUser, Depends(require_roles(secret_getter=lambda: get_settings().jwt_secret))
]
StudentDep = Annotated[
    CurrentUser,
    Depends(require_roles("student", secret_getter=lambda: get_settings().jwt_secret)),
]
StaffDep = Annotated[
    CurrentUser,
    Depends(require_roles("staff", secret_getter=lambda: get_settings().jwt_secret)),
]
AdminDep = Annotated[
    CurrentUser,
    Depends(require_roles("admin", secret_getter=lambda: get_settings().jwt_secret)),
]
InternalDep = Annotated[
    None, Depends(internal_token_dependency(lambda: get_settings().internal_token))
]
IdentityDep = Annotated[InternalClient, Depends(identity_client)]
DirectoryDep = Annotated[InternalClient, Depends(directory_client)]


def _checked_admin(current: AdminDep) -> CurrentUser:
    projection = identity_client().request(
        "GET", f"/internal/users/{current.id}/projection", expected_status=(200, 404)
    )
    if (
        not isinstance(projection, dict)
        or "user_id" not in projection
        or projection.get("role") != "admin"
        or not projection.get("is_active")
    ):
        raise AppError(ErrorCode.FORBIDDEN, "账号已被停用或不再具备管理员权限")
    return current


AdminActorDep = Annotated[CurrentUser, Depends(_checked_admin)]
