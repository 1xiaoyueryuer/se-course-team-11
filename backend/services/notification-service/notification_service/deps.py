"""FastAPI 依赖：数据库会话、当前用户、内部客户端与内部令牌。"""

from collections.abc import Iterator
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from notification_service.config import get_settings
from notification_service.db import get_database
from se_course_common.db import session_dependency
from se_course_common.internal import InternalClient, internal_token_dependency
from se_course_common.pagination import PageParams, page_params
from se_course_common.security import CurrentUser, require_roles


def get_session() -> Iterator[Session]:
    yield from session_dependency(get_database())()


@lru_cache
def consultation_client() -> InternalClient:
    settings = get_settings()
    return InternalClient(
        base_url=settings.consultation_base_url,
        internal_token=settings.internal_token,
        service_label="咨询办理服务",
    )


@lru_cache
def identity_client() -> InternalClient:
    settings = get_settings()
    return InternalClient(
        base_url=settings.identity_base_url,
        internal_token=settings.internal_token,
        service_label="身份服务",
    )


@lru_cache
def ai_client() -> InternalClient:
    settings = get_settings()
    return InternalClient(
        base_url=settings.ai_base_url,
        internal_token=settings.internal_token,
        service_label="智能问答服务",
    )


def close_upstream_clients() -> None:
    if consultation_client.cache_info().currsize:
        consultation_client().close()
        consultation_client.cache_clear()
    if identity_client.cache_info().currsize:
        identity_client().close()
        identity_client.cache_clear()
    if ai_client.cache_info().currsize:
        ai_client().close()
        ai_client.cache_clear()


SessionDep = Annotated[Session, Depends(get_session)]
PageQuery = Annotated[PageParams, Depends(page_params)]
CurrentUserDep = Annotated[
    CurrentUser, Depends(require_roles(secret_getter=lambda: get_settings().jwt_secret))
]
InternalDep = Annotated[
    None, Depends(internal_token_dependency(lambda: get_settings().internal_token))
]
ConsultationDep = Annotated[InternalClient, Depends(consultation_client)]
IdentityDep = Annotated[InternalClient, Depends(identity_client)]
AIDep = Annotated[InternalClient, Depends(ai_client)]
