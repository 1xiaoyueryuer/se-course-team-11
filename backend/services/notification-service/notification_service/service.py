"""站内消息查询与已读规则；worker 的生成／重试规则在 ``worker.py``。"""

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from notification_service import models
from se_course_common.errors import AppError, ErrorCode
from se_course_common.pagination import PageParams, build_page
from se_course_common.security import CurrentUser


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _message_view(row: models.Message) -> dict[str, Any]:
    return {
        "id": row.id,
        "type": row.message_type,
        "title": row.title,
        "body": row.body,
        "consultation_id": row.consultation_id,
        "supervision_id": row.supervision_id,
        "created_at": _iso(row.created_at),
        "read_at": _iso(row.read_at),
        "is_read": row.read_at is not None,
    }


def list_messages(
    session: Session,
    *,
    actor: CurrentUser,
    params: PageParams,
    message_type: str | None = None,
    unread: bool | None = None,
) -> dict[str, Any]:
    if message_type is not None and message_type not in models.MESSAGE_TYPES:
        raise AppError(
            ErrorCode.VALIDATION_FAILED,
            "消息类型取值不合法",
            field_errors={"type": "取值不合法"},
        )
    query = select(models.Message).where(
        models.Message.recipient_user_id == actor.id
    )
    if message_type is not None:
        query = query.where(models.Message.message_type == message_type)
    if unread is True:
        query = query.where(models.Message.read_at.is_(None))
    elif unread is False:
        query = query.where(models.Message.read_at.is_not(None))
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.order_by(models.Message.created_at.desc(), models.Message.id.desc())
        .offset(params.offset)
        .limit(params.limit)
    )
    return build_page([_message_view(row) for row in rows], params, total)


def unread_count(session: Session, *, actor: CurrentUser) -> dict[str, int]:
    count = (
        session.scalar(
            select(func.count())
            .select_from(models.Message)
            .where(
                models.Message.recipient_user_id == actor.id,
                models.Message.read_at.is_(None),
            )
        )
        or 0
    )
    return {"count": count}


def mark_read(
    session: Session, *, actor: CurrentUser, message_id: int
) -> dict[str, Any]:
    message = session.scalars(
        select(models.Message)
        .where(
            models.Message.id == message_id,
            models.Message.recipient_user_id == actor.id,
        )
        .with_for_update()
    ).one_or_none()
    if message is None:
        # 非收件人与不存在同一语义，避免枚举他人的消息。
        raise AppError(ErrorCode.NOT_FOUND, "消息不存在")
    if message.read_at is None:
        message.read_at = _now()
        session.flush()
    return {
        "id": message.id,
        "read_at": _iso(message.read_at),
        "is_read": True,
    }
