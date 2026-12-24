"""智能问答会话、反馈与来源浏览接口。

- 会话：列表、详情、新建、逻辑删除（学生本人）。
- 反馈：赞／踩（学生本人，每消息至多一条，重复提交为更新）。
- 来源浏览：导入语料的只读懒加载列表与详情（含时间线），登录后可见。
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, func as sa_func, select

from ai_service.deps import SessionDep, StudentUserDep
from ai_service.models import (
    AiConversation,
    AiFeedback,
    AiMessage,
    ImportedConsultation,
)
from ai_service.schemas import (
    ConversationCreateRequest,
    ConversationDetailOut,
    ConversationOut,
    FeedbackRequest,
    FeedbackOut,
    ImportedConsultationDetailOut,
    ImportedConsultationListItem,
    ImportedEventOut,
)
from se_course_common.pagination import Page, PageParams, page_params, build_page

router = APIRouter(prefix="/api/v1/ai", tags=["conversations"])

PageQuery = Annotated[PageParams, Depends(page_params)]


# ── 会话 ──


@router.get("/conversations", response_model=Page[ConversationOut], summary="历史对话列表")
def list_conversations(
    session: SessionDep,
    current: StudentUserDep,
    params: PageQuery,
):
    total = session.scalar(
        select(sa_func.count(AiConversation.id)).where(
            AiConversation.student_id == current.id,
            AiConversation.deleted_at.is_(None),
        )
    ) or 0
    rows = session.scalars(
        select(AiConversation)
        .where(AiConversation.student_id == current.id)
        .where(AiConversation.deleted_at.is_(None))
        .order_by(desc(AiConversation.updated_at))
        .offset(params.offset)
        .limit(params.limit)
    ).all()
    items = [ConversationOut.model_validate(r, from_attributes=True) for r in rows]
    return build_page(items, params, total)


@router.get("/conversations/{conversation_id}", response_model=ConversationDetailOut, summary="对话详情与消息")
def get_conversation(
    conversation_id: int,
    session: SessionDep,
    current: StudentUserDep,
):
    conversation = session.get(AiConversation, conversation_id)
    if conversation is None or conversation.deleted_at is not None:
        from se_course_common.errors import AppError, ErrorCode
        raise AppError(ErrorCode.NOT_FOUND, "会话不存在")
    if conversation.student_id != current.id:
        from se_course_common.errors import AppError, ErrorCode
        raise AppError(ErrorCode.FORBIDDEN, "无权访问此会话")
    return ConversationDetailOut.model_validate(conversation, from_attributes=True)


@router.post("/conversations", status_code=201, summary="新建对话")
def create_conversation(
    body: ConversationCreateRequest,
    session: SessionDep,
    current: StudentUserDep,
):
    title = (body.title if body.title else "新的对话")[:120]
    conv = AiConversation(student_id=current.id, title=title)
    session.add(conv)
    session.flush()
    return {"id": conv.id, "title": conv.title}


@router.delete("/conversations/{conversation_id}", status_code=204, summary="删除对话（逻辑删除）")
def delete_conversation(
    conversation_id: int,
    session: SessionDep,
    current: StudentUserDep,
):
    conversation = session.get(AiConversation, conversation_id)
    if conversation is None or conversation.deleted_at is not None:
        from se_course_common.errors import AppError, ErrorCode
        raise AppError(ErrorCode.NOT_FOUND, "会话不存在")
    if conversation.student_id != current.id:
        from se_course_common.errors import AppError, ErrorCode
        raise AppError(ErrorCode.FORBIDDEN, "无权操作此会话")
    from datetime import datetime, timezone
    conversation.deleted_at = datetime.now(timezone.utc)
    session.flush()
    return None


# ── 反馈 ──


@router.post(
    "/messages/{message_id}/feedback",
    response_model=FeedbackOut,
    summary="赞／踩（重复提交覆盖上次）",
)
def set_feedback(
    message_id: int,
    body: FeedbackRequest,
    session: SessionDep,
    current: StudentUserDep,
):
    # 消息归属校验
    message = session.get(AiMessage, message_id)
    if message is None:
        from se_course_common.errors import AppError, ErrorCode
        raise AppError(ErrorCode.NOT_FOUND, "消息不存在")
    conversation = session.get(AiConversation, message.conversation_id)
    if conversation is None or conversation.student_id != current.id:
        from se_course_common.errors import AppError, ErrorCode
        raise AppError(ErrorCode.FORBIDDEN, "无权操作此消息")

    existing = session.scalar(
        select(AiFeedback).where(
            AiFeedback.message_id == message_id, AiFeedback.user_id == current.id
        )
    )
    if existing is not None:
        existing.rating = body.rating
        session.flush()
        return FeedbackOut(message_id=message_id, rating=body.rating)  # type: ignore[arg-type]
    feedback = AiFeedback(message_id=message_id, user_id=current.id, rating=body.rating)
    session.add(feedback)
    session.flush()
    return FeedbackOut(message_id=message_id, rating=body.rating)  # type: ignore[arg-type]


# ── 来源浏览（导入语料只读列表 + 详情含时间线）──


@router.get(
    "/sources",
    response_model=Page[ImportedConsultationListItem],
    summary="导入语料浏览（登录后可见）",
)
def list_sources(
    session: SessionDep,
    current: StudentUserDep,
    params: PageQuery,
    unit_name: Annotated[str | None, Query(max_length=100, description="按单位名称过滤")] = None,
    status: Annotated[str | None, Query(description="状态：submitted / replied / closed")] = None,
    keyword: Annotated[str | None, Query(max_length=100, description="按提问文本模糊查")] = None,
):
    conditions = []
    if unit_name:
        conditions.append(ImportedConsultation.unit_name == unit_name)
    if status:
        conditions.append(ImportedConsultation.status == status)
    if keyword:
        conditions.append(ImportedConsultation.question.ilike(f"%{keyword}%"))

    total = session.scalar(
        select(sa_func.count(ImportedConsultation.id)).where(*conditions)
    ) or 0
    rows = session.scalars(
        select(ImportedConsultation)
        .where(*conditions)
        .order_by(desc(ImportedConsultation.id))
        .offset(params.offset)
        .limit(params.limit)
    ).all()
    items = [ImportedConsultationListItem.model_validate(r, from_attributes=True) for r in rows]
    return build_page(items, params, total)


@router.get(
    "/sources/{source_id}",
    response_model=ImportedConsultationDetailOut,
    summary="导入语料记录详情（含时间线）",
)
def get_source(
    source_id: int,
    session: SessionDep,
    current: StudentUserDep,
):
    record = session.get(ImportedConsultation, source_id)
    if record is None:
        from se_course_common.errors import AppError, ErrorCode
        raise AppError(ErrorCode.NOT_FOUND, "记录不存在")
    return ImportedConsultationDetailOut.model_validate(record, from_attributes=True)