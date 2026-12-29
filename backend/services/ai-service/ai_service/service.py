"""智能问答服务层：聊天编排、会话管理、反馈、来源浏览。

聊天流程：
1. 脱敏用户问题（电话正则替换，满足 BR-22 / 架构方案 §4 脱敏要求）
2. 获取或创建会话 → 保存用户消息
3. 检索（BM25＋向量 RRF 混合，见 retrieval.py）
    - 无文档达到 RRF 门槛 → 无依据拒答（has_basis=False），不调模型
4. 有依据 → 拼装上下文 → 调用中转站聊天模型 → 保存助手消息＋引用
"""

from __future__ import annotations

import logging
import re
import time
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ai_service.config import Settings, get_settings
from ai_service.models import (
    AiCitation,
    AiConversation,
    AiFeedback,
    AiMessage,
    ImportedConsultation,
    ImportedEvent,
)
from ai_service.prompts import (
    SYSTEM_PROMPT,
    build_context,
    build_refusal_answer,
)
from ai_service.retrieval import RetrievedDocument, registry, filter_relevant_documents
from ai_service.model_relay import ModelRelay, RelayError

logger = logging.getLogger(__name__)

# 中国大陆手机号（含"原号已停用／申诉中"等前缀，替换后示出遮挡版本）
_PHONE_RE = re.compile(r"((?<!\d)(1[3-9]\d{9})(?!\d))")
_ID_CARD_RE = re.compile(r"(?<!\d)(\d{6})\d{8}(\d{3}[\dXx])(?!\d)")
_STUDENT_NO_RE = re.compile(r"(?<!\d)(\d{2})\d{6,8}(\d{2})(?!\d)")


def mask_phones(text: str) -> str:
    """遮挡用户问题中的手机号（与 shared privacy.mask_phone 一致：前 3 + **** + 后 4）。"""

    return _PHONE_RE.sub(lambda m: f"{m.group(2)[:3]}****{m.group(2)[-4:]}", text)


def mask_sensitive_text(text: str | None) -> str:
    """导入语料入库前的 defensively 脱敏：手机号、身份证号、学号／工号。"""

    result = mask_phones(text or "")
    result = _ID_CARD_RE.sub(lambda m: f"{m.group(1)}********{m.group(2)}", result)
    result = _STUDENT_NO_RE.sub(lambda m: f"{m.group(1)}******{m.group(2)}", result)
    return result


# ── 聊天编排 ──


def process_chat(
    *,
    session: Session,
    question: str,
    student_id: int,
    conversation_id: int | None,
    relay: ModelRelay | None,
    settings: Settings | None = None,
) -> tuple[ChatMessageOut, AiMessage]:
    """聊天主流程（非流式）；返回序列化的消息对象与 ORM 对象供引用保存。"""

    if settings is None:
        settings = get_settings()
    cleaned = mask_phones(question.strip())[: settings.question_max_chars]
    if not cleaned:
        raise ValueError("提问内容不能为空")

    # 会话管理
    if conversation_id is not None:
        conversation = session.get(AiConversation, conversation_id)
        if conversation is None or conversation.student_id != student_id or conversation.deleted_at is not None:
            raise LookupError("会话不存在或无权访问")
        conv_to_save = conversation
    else:
        title = cleaned[:80] + ("…" if len(cleaned) > 80 else "")
        conv_to_save = AiConversation(student_id=student_id, title=title)
        session.add(conv_to_save)
        session.flush()

    # 保存用户消息
    user_msg = AiMessage(
        conversation_id=conv_to_save.id, role="user", content=cleaned, generation_status="completed"
    )
    session.add(user_msg)
    session.flush()

    # 检索
    started = time.monotonic()

    # 向量检索（异步 → 同步转异步需要 relay 是同步的…但这里 service 是同步函数。
    # chat endpoint 用 async；service 的同步版本留给测试或同步上下文。
    # 实际 async 调用在 router_chat.py 里完成：先 async 拿 query_vector，
    # 再调 sync process_chat_with_vector()。这里提供同步入口给测试。）
    results = registry.search(cleaned, query_vector=None, settings=settings)

    top_k = filter_relevant_documents(results, settings)
    has_basis = bool(top_k)

    latency_ms = int((time.monotonic() - started) * 1000)

    if not has_basis:
        assistant_msg = AiMessage(
            conversation_id=conv_to_save.id,
            role="assistant",
            content=build_refusal_answer(),
            generation_status="completed",
            has_basis=False,
            latency_ms=latency_ms,
        )
        session.add(assistant_msg)
        session.flush()
        conv_to_save.updated_at = assistant_msg.created_at  # type: ignore[attr-defined]
        return _message_out(assistant_msg), assistant_msg

    # 有依据：调 LLM
    if relay is None:
        assistant_msg = AiMessage(
            conversation_id=conv_to_save.id,
            role="assistant",
            content="模型服务未配置，暂时无法生成回答。请联系管理员配置中转站令牌。",
            generation_status="failed",
            has_basis=None,
            error_message="模型服务未配置调用令牌",
            latency_ms=latency_ms,
        )
        session.add(assistant_msg)
        session.flush()
        return _message_out(assistant_msg), assistant_msg

    context = build_context(top_k)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"来源文档：\n\n{context}\n\n用户问题：{cleaned}\n\n请根据以上来源文档回答问题。"},
    ]

    try:
        answer = relay.chat_complete(messages)
        assistant_msg = AiMessage(
            conversation_id=conv_to_save.id,
            role="assistant",
            content=answer,
            generation_status="completed",
            has_basis=True,
            model=settings.llm_chat_model,
            latency_ms=latency_ms,
        )
        session.add(assistant_msg)
        session.flush()
        _save_citations(session, assistant_msg.id, top_k)
        session.flush()
        session.refresh(assistant_msg)
        conv_to_save.updated_at = assistant_msg.created_at  # type: ignore[attr-defined]
        return _message_out(assistant_msg), assistant_msg

    except RelayError as exc:
        assistant_msg = AiMessage(
            conversation_id=conv_to_save.id,
            role="assistant",
            content=str(exc),
            generation_status="failed",
            has_basis=None,
            error_message=str(exc),
            latency_ms=latency_ms,
        )
        session.add(assistant_msg)
        session.flush()
        return _message_out(assistant_msg), assistant_msg


def process_chat_with_vector(
    *,
    session: Session,
    question: str,
    student_id: int,
    conversation_id: int | None,
    query_vector: list[float] | None,
    relay: ModelRelay | None,
    settings: Settings | None = None,
) -> tuple[ChatMessageOut, AiMessage]:
    """与 process_chat 相同，但允许外层异步获取查询向量后传入。"""

    if settings is None:
        settings = get_settings()
    if query_vector is None:
        return process_chat(
            session=session, question=question, student_id=student_id,
            conversation_id=conversation_id, relay=relay, settings=settings,
        )

    cleaned = mask_phones(question.strip())[: settings.question_max_chars]
    if not cleaned:
        raise ValueError("提问内容不能为空")

    if conversation_id is not None:
        conversation = session.get(AiConversation, conversation_id)
        if conversation is None or conversation.student_id != student_id or conversation.deleted_at is not None:
            raise LookupError("会话不存在或无权访问")
    else:
        title = cleaned[:80] + ("…" if len(cleaned) > 80 else "")
        conversation = AiConversation(student_id=student_id, title=title)
        session.add(conversation)
        session.flush()
        conversation_id = conversation.id

    user_msg = AiMessage(
        conversation_id=conversation_id, role="user", content=cleaned, generation_status="completed"
    )
    session.add(user_msg)
    session.flush()

    started = time.monotonic()
    results = registry.search(cleaned, query_vector=query_vector, settings=settings)
    top_k = filter_relevant_documents(results, settings)
    has_basis = bool(top_k)
    latency_ms = int((time.monotonic() - started) * 1000)

    if not has_basis:
        assistant_msg = AiMessage(
            conversation_id=conversation_id, role="assistant",
            content=build_refusal_answer(), generation_status="completed",
            has_basis=False, latency_ms=latency_ms,
        )
        session.add(assistant_msg)
        return _message_out(assistant_msg), assistant_msg

    if relay is None:
        assistant_msg = AiMessage(
            conversation_id=conversation_id, role="assistant",
            content="模型服务未配置，暂时无法生成回答。请联系管理员配置中转站令牌。",
            generation_status="failed", has_basis=None,
            error_message="模型服务未配置调用令牌", latency_ms=latency_ms,
        )
        session.add(assistant_msg)
        return _message_out(assistant_msg), assistant_msg

    context = build_context(top_k)
    msg_payload = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"来源文档：\n\n{context}\n\n用户问题：{cleaned}\n\n请根据以上来源文档回答问题。"},
    ]

    try:
        answer = relay.chat_complete(msg_payload)
    except RelayError as exc:
        assistant_msg = AiMessage(
            conversation_id=conversation_id, role="assistant",
            content=str(exc), generation_status="failed",
            has_basis=None, error_message=str(exc), latency_ms=latency_ms,
        )
        session.add(assistant_msg)
        return _message_out(assistant_msg), assistant_msg

    assistant_msg = AiMessage(
        conversation_id=conversation_id, role="assistant",
        content=answer, generation_status="completed",
        has_basis=True, model=settings.llm_chat_model, latency_ms=latency_ms,
    )
    session.add(assistant_msg)
    session.flush()
    _save_citations(session, assistant_msg.id, top_k)
    session.flush()
    session.refresh(assistant_msg)
    return _message_out(assistant_msg), assistant_msg


# ── 引用保存 ──


def _save_citations(
    session: Session,
    message_id: int,
    documents: list[RetrievedDocument],
    answer: str = "",
) -> None:
    """保存引用。``referenced`` 依据回答正文是否出现 ``[来源 N]`` 标记来判定。"""

    import re

    marked = {int(n) for n in re.findall(r"\[来源\s*(\d+)\]", answer or "")}
    for rank, doc in enumerate(documents, 1):
        session.add(
            AiCitation(
                message_id=message_id,
                document_id=doc.document_id,
                rank=rank,
                rrf_score=doc.rrf_score,
                referenced=rank in marked,
                consultation_id=doc.consultation_id,
                unit_name=doc.unit_name,
                published_at=doc.published_at,
                source_url=doc.source_url,
                snippet=doc.snippet,
            )
        )


# ── 序列化 ──


def _message_out(msg: AiMessage) -> ChatMessageOut:
    from ai_service.schemas import ChatMessageOut, CitationOut  # noqa: PLC0415

    # 注意：不能直接用 msg.citations —— AiMessage.citations 是 selectin 预加载的空列表，
    # 新建的 AiCitation 还没进该 collection，必须用 session 查询刷新。
    citations_orm = []
    try:
        citations_orm = list(msg.citations or [])
    except Exception:
        citations_orm = []
    if not citations_orm and getattr(msg, "id", None):
        from sqlalchemy import select
        from ai_service.models import AiCitation
        from ai_service.db import get_database

        try:
            with get_database().session_scope() as session:
                citations_orm = list(
                    session.scalars(
                        select(AiCitation)
                        .where(AiCitation.message_id == msg.id)
                        .order_by(AiCitation.rank)
                    ).all()
                )
        except Exception:
            citations_orm = []
    citations = [CitationOut.model_validate(c, from_attributes=True) for c in citations_orm]
    return ChatMessageOut(
        id=msg.id,
        conversation_id=msg.conversation_id,
        role=msg.role,  # type: ignore[arg-type]
        content=msg.content,
        generation_status=msg.generation_status,  # type: ignore[arg-type]
        has_basis=msg.has_basis,
        error_message=msg.error_message,
        model=msg.model,
        latency_ms=msg.latency_ms,
        created_at=msg.created_at,
        citations=citations,
    )


# ── 会话管理 ──


def list_conversations(session: Session, student_id: int, *, page: int, page_size: int) -> dict:
    from ai_service.schemas import ConversationOut  # noqa: PLC0415

    base = (
        select(AiConversation)
        .where(AiConversation.student_id == student_id)
        .where(AiConversation.deleted_at.is_(None))
    )
    total = session.scalar(select(func).select(base.subquery()).func.count())  # ... use a subquery count

    # Simpler:
    from sqlalchemy import func as sa_func, desc
    total = session.scalar(
        select(sa_func.count(AiConversation.id)).where(
            AiConversation.student_id == student_id,
            AiConversation.deleted_at.is_(None),
        )
    )
    rows = session.scalars(
        select(AiConversation)
        .where(AiConversation.student_id == student_id)
        .where(AiConversation.deleted_at.is_(None))
        .order_by(desc(AiConversation.updated_at))
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = [ConversationOut.model_validate(r, from_attributes=True) for r in rows]
    return {"items": items, "page": page, "page_size": page_size, "total": total or 0}


def get_conversation(session: Session, conversation_id: int, student_id: int) -> dict:
    from ai_service.schemas import ConversationDetailOut  # noqa: PLC0415

    conversation = session.get(AiConversation, conversation_id)
    if conversation is None or conversation.deleted_at is not None:
        raise LookupError("会话不存在")
    if conversation.student_id != student_id:
        raise PermissionError("无权访问此会话")
    return ConversationDetailOut.model_validate(conversation, from_attributes=True)


def create_conversation(session: Session, student_id: int, title: str | None = None) -> AiConversation:
    conv = AiConversation(student_id=student_id, title=(title or "新的对话")[:120])
    session.add(conv)
    session.flush()
    return conv


def delete_conversation(session: Session, conversation_id: int, student_id: int) -> None:
    conversation = session.get(AiConversation, conversation_id)
    if conversation is None or conversation.deleted_at is not None:
        raise LookupError("会话不存在")
    if conversation.student_id != student_id:
        raise PermissionError("无权操作此会话")
    from datetime import datetime, timezone
    conversation.deleted_at = datetime.now(timezone.utc)
    session.flush()


# ── 反馈 ──


def set_feedback(
    session: Session, message_id: int, user_id: int, rating: Literal["up", "down"]
) -> AiFeedback:
    from ai_service.schemas import FeedbackOut  # noqa: PLC0415

    existing = session.scalar(
        select(AiFeedback).where(
            AiFeedback.message_id == message_id, AiFeedback.user_id == user_id
        )
    )
    if existing is not None:
        existing.rating = rating
        session.flush()
        return existing
    feedback = AiFeedback(message_id=message_id, user_id=user_id, rating=rating)
    session.add(feedback)
    session.flush()
    return feedback


# ── 来源浏览 ──


def list_imported(
    session: Session,
    *,
    page: int,
    page_size: int,
    unit_name: str | None = None,
    status: str | None = None,
    keyword: str | None = None,
) -> dict:
    from ai_service.schemas import ImportedConsultationListItem  # noqa: PLC0415
    from sqlalchemy import desc, func as sa_func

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
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = [ImportedConsultationListItem.model_validate(r, from_attributes=True) for r in rows]
    return {"items": items, "page": page, "page_size": page_size, "total": total}


def get_imported(session: Session, consultation_id: int) -> dict:
    from ai_service.schemas import ImportedConsultationDetailOut  # noqa: PLC0415

    record = session.get(ImportedConsultation, consultation_id)
    if record is None:
        raise LookupError("记录不存在")
    return ImportedConsultationDetailOut.model_validate(record, from_attributes=True)
