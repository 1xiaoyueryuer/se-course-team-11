"""智能问答服务的依赖：学生身份校验与咨询办理服务内部客户端。"""

from functools import lru_cache
from typing import Annotated

from fastapi import Depends

from ai_service.config import get_settings
from se_course_common.internal import InternalClient
from se_course_common.security import CurrentUser, require_roles


@lru_cache
def consultation_client() -> InternalClient:
    settings = get_settings()
    return InternalClient(
        base_url=settings.consultation_base_url,
        internal_token=settings.internal_token,
        service_label="咨询办理服务",
    )


def close_consultation_client() -> None:
    if consultation_client.cache_info().currsize:
        consultation_client().close()
        consultation_client.cache_clear()


StudentDep = Annotated[
    CurrentUser,
    Depends(require_roles("student", secret_getter=lambda: get_settings().jwt_secret)),
]
