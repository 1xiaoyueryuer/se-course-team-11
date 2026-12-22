"""FastAPI 依赖：数据库会话、当前用户与角色、内部调用令牌。"""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from identity_service.config import get_settings
from identity_service.db import get_database
from se_course_common.db import session_dependency
from se_course_common.internal import internal_token_dependency
from se_course_common.security import CurrentUser, require_roles


def get_session() -> Iterator[Session]:
    yield from session_dependency(get_database())()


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


def _checked_admin(session: SessionDep, current: AdminDep) -> CurrentUser:
    """管理员接口在执行前重新校验账号状态，停用或改口令后的旧令牌不能继续管理账号。"""

    from identity_service import service

    service.checked_current_user(session, current=current)
    return current


AdminActorDep = Annotated[CurrentUser, Depends(_checked_admin)]
