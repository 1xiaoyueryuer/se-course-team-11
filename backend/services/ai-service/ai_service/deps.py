"""FastAPI 依赖：数据库会话、当前学生、内部令牌。

AI 问答面向学生角色（FR-18）；会话、消息、反馈均限本人操作。
"""

from collections.abc import Iterator
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from ai_service.config import get_settings
from ai_service.db import get_database
from se_course_common.db import session_dependency
from se_course_common.internal import internal_token_dependency
from se_course_common.security import CurrentUser, require_roles


def get_session() -> Iterator[Session]:
    yield from session_dependency(get_database())()


SessionDep = Annotated[Session, Depends(get_session)]

StudentUserDep = Annotated[
    CurrentUser, Depends(require_roles("student", secret_getter=lambda: get_settings().jwt_secret))
]

InternalDep = Annotated[
    None, Depends(internal_token_dependency(lambda: get_settings().internal_token))
]


@lru_cache
def get_model_relay():
    """缓存的异步中站转客户端（由 lifespan 管理生命周期）。"""

    from ai_service.model_relay import ModelRelay  # noqa: PLC0415 - 避免循环导入

    return ModelRelay(get_settings())