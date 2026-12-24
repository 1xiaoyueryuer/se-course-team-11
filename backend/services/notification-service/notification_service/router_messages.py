"""消息中心对外接口：本人消息列表、未读数与标记已读。"""

from typing import Annotated

from fastapi import APIRouter, Query

from notification_service import service
from notification_service.deps import CurrentUserDep, PageQuery, SessionDep

router = APIRouter(prefix="/api/v1", tags=["messages"])


@router.get("/messages", summary="本人消息列表")
def list_messages(
    session: SessionDep,
    actor: CurrentUserDep,
    params: PageQuery,
    type: Annotated[
        str | None,
        Query(description="消息类型：consultation_closed／supervision_timeout"),
    ] = None,
    unread: Annotated[
        bool | None,
        Query(description="true 只看未读，false 只看已读，缺省全部"),
    ] = None,
) -> dict:
    return service.list_messages(
        session, actor=actor, params=params, message_type=type, unread=unread
    )


@router.get("/messages/unread-count", summary="本人未读消息数")
def unread_count(session: SessionDep, actor: CurrentUserDep) -> dict:
    return service.unread_count(session, actor=actor)


@router.post("/messages/{message_id}/read", summary="标记本人消息已读")
def mark_read(message_id: int, session: SessionDep, actor: CurrentUserDep) -> dict:
    return service.mark_read(session, actor=actor, message_id=message_id)
