"""智能问答聊天接口：POST /api/v1/ai/chat（JSON 与 SSE 流式）。

JSON 响应：``ChatResponse``（含 message、citations、has_basis、transfer_hint）。
SSE：``Accept: text/event-stream`` 或 ``stream: true`` 时逐事件推送，
事件类型：``meta`` → ``delta*`` → ``citations`` → ``done`` 或 ``error``。
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import AsyncIterator

from fastapi import APIRouter, Request
from starlette.responses import StreamingResponse

from ai_service.config import get_settings
from ai_service.deps import SessionDep, StudentUserDep, get_model_relay
from ai_service.model_relay import RelayError
from ai_service.models import AiConversation, AiMessage
from ai_service.prompts import SYSTEM_PROMPT, build_context, build_refusal_answer
from ai_service.relevance import verify_relevance
from ai_service.retrieval import registry, filter_relevant_documents
from ai_service.schemas import (
    ChatRequest,
    ChatResponse,
    CitationOut,
    ChatMessageOut,
)
from ai_service.service import _message_out, _save_citations, mask_phones

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/ai", tags=["chat"])

CITATION_MISSING_ERROR = "模型输出缺少有效来源引用，无法据此回答；请点击「转人工咨询」。"


def _cited_ranks(answer: str) -> set[int]:
    return {int(n) for n in re.findall(r"\[来源\s*(\d+)\]", answer)}


def _valid_citations(answer: str, doc_count: int) -> bool:
    ranks = _cited_ranks(answer)
    return bool(ranks) and all(1 <= rank <= doc_count for rank in ranks)


@router.post("/chat", summary="发送问题，获取智能回答")
async def chat(
    body: ChatRequest,
    request: Request,
    session: SessionDep,
    current: StudentUserDep,
):
    settings = get_settings()
    cleaned = mask_phones(body.question.strip())[: settings.question_max_chars]
    if not cleaned:
        from se_course_common.errors import AppError, ErrorCode
        raise AppError(ErrorCode.VALIDATION_FAILED, "提问内容不能为空")

    relay = get_model_relay()
    use_sse = body.stream or (request.headers.get("accept") or "").startswith("text/event-stream")

    if use_sse:
        return StreamingResponse(
            _sse_chat(session, cleaned, current.id, body.conversation_id, relay, settings),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    # ── 非流式 JSON ──
    conversation = await _get_or_create_conv(session, cleaned, current.id, body.conversation_id)
    user_msg = AiMessage(
        conversation_id=conversation.id, role="user", content=cleaned, generation_status="completed"
    )
    session.add(user_msg)
    session.flush()

    # 向量
    query_vector = None
    if relay is not None and settings.embedding_ready and registry.ready:
        try:
            query_vector = await relay.embed_query(cleaned)
        except Exception:
            logger.warning("查询向量获取失败，本次仅用 BM25", exc_info=True)

    # 模型未配置：如实告知，而不是给一条「查不到」的假拒答
    if relay is None:
        assistant = AiMessage(
            conversation_id=conversation.id, role="assistant",
            content="模型服务未配置，暂时无法生成回答。请联系管理员配置中转站令牌。",
            generation_status="failed", has_basis=None,
            error_message="模型服务未配置调用令牌",
        )
        session.add(assistant)
        session.flush()
        return ChatResponse(
            conversation_id=conversation.id, message=_message_out(assistant),
            answered=False, transfer_hint=True,
        )

    results = registry.search(cleaned, query_vector=query_vector, settings=settings)
    top_k = filter_relevant_documents(results, settings)

    # 语义相关性 / 能力边界审核：只是词面相似的不算数
    in_scope, top_k = await verify_relevance(relay, cleaned, top_k)
    has_basis = in_scope and bool(top_k)

    if not has_basis:
        assistant = AiMessage(
            conversation_id=conversation.id, role="assistant",
            content=build_refusal_answer(), generation_status="completed", has_basis=False,
        )
        session.add(assistant)
        session.flush()
        return ChatResponse(
            conversation_id=conversation.id, message=_message_out(assistant),
            answered=False, transfer_hint=True,
        )

    context = build_context(top_k)
    msgs = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"来源文档：\n\n{context}\n\n用户问题：{cleaned}\n\n请根据以上来源文档回答问题。"},
    ]

    started = time.monotonic()
    try:
        answer = await relay.chat_complete(msgs)
        latency_ms = int((time.monotonic() - started) * 1000)
    except RelayError as exc:
        assistant = AiMessage(
            conversation_id=conversation.id, role="assistant",
            content=str(exc), generation_status="failed",
            has_basis=None, error_message=str(exc),
        )
        session.add(assistant)
        session.flush()
        return ChatResponse(
            conversation_id=conversation.id, message=_message_out(assistant),
            answered=False, transfer_hint=True,
        )

    if not _valid_citations(answer, len(top_k)):
        assistant = AiMessage(
            conversation_id=conversation.id, role="assistant",
            content=CITATION_MISSING_ERROR, generation_status="failed",
            has_basis=None, error_message=CITATION_MISSING_ERROR,
        )
        session.add(assistant)
        session.flush()
        return ChatResponse(
            conversation_id=conversation.id, message=_message_out(assistant),
            answered=False, transfer_hint=True,
        )

    assistant = AiMessage(
        conversation_id=conversation.id, role="assistant",
        content=answer, generation_status="completed",
        has_basis=True, model=settings.llm_chat_model, latency_ms=latency_ms,
    )
    session.add(assistant)
    session.flush()
    _save_citations(session, assistant.id, top_k, answer)
    session.flush()
    session.refresh(assistant)
    conversation.updated_at = assistant.created_at  # type: ignore[attr-defined]
    return ChatResponse(
        conversation_id=conversation.id,
        message=_message_out(assistant), answered=True, transfer_hint=False,
    )


# ── SSE 流式 ──


async def _sse_chat(
    session,
    question: str,
    student_id: int,
    conversation_id: int | None,
    relay,
    settings,
) -> AsyncIterator[bytes]:
    conversation = await _get_or_create_conv(session, question, student_id, conversation_id)
    user_msg = AiMessage(
        conversation_id=conversation.id, role="user", content=question,
        generation_status="completed",
    )
    session.add(user_msg)
    session.flush()

    query_vector = None
    if relay is not None and settings.embedding_ready and registry.ready:
        try:
            query_vector = await relay.embed_query(question)
        except Exception:
            logger.warning("查询向量获取失败，本次仅用 BM25", exc_info=True)

    if relay is None:
        session.add(AiMessage(
            conversation_id=conversation.id, role="assistant",
            content="模型服务未配置，暂时无法生成回答。",
            generation_status="failed", has_basis=None,
            error_message="模型服务未配置调用令牌",
        ))
        session.flush()
        yield _sse_event("meta", {"conversation_id": conversation.id})
        yield _sse_event("delta", {"content": "模型服务未配置，暂时无法生成回答。"})
        yield _sse_event("error", {"message": "模型服务未配置调用令牌"})
        return

    try:
        results = registry.search(question, query_vector=query_vector, settings=settings)
    except RuntimeError as exc:
        yield _sse_event("meta", {"conversation_id": conversation.id})
        yield _sse_event("error", {"message": "检索索引未就绪，请稍后重试或通过人工咨询"})
        session.add(AiMessage(
            conversation_id=conversation.id, role="assistant",
            content="检索索引未就绪，请稍后重试或通过人工咨询。",
            generation_status="failed", has_basis=None,
            error_message=str(exc),
        ))
        session.flush()
        return
    top_k = filter_relevant_documents(results, settings)

    # 语义相关性 / 能力边界审核：只是词面相似的不算数
    in_scope, top_k = await verify_relevance(relay, question, top_k)
    has_basis = in_scope and bool(top_k)

    if not has_basis:
        assistant = AiMessage(
            conversation_id=conversation.id, role="assistant",
            content=build_refusal_answer(), generation_status="completed", has_basis=False,
        )
        session.add(assistant)
        session.flush()
        yield _sse_event("meta", {"conversation_id": conversation.id})
        yield _sse_event("delta", {"content": build_refusal_answer()})
        yield _sse_event("citations", {"items": []})
        yield _sse_event("done", {"has_basis": False, "transfer_hint": True})
        return

    context = build_context(top_k)
    msgs = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"来源文档：\n\n{context}\n\n用户问题：{question}\n\n请根据以上来源文档回答问题。"},
    ]

    yield _sse_event("meta", {"conversation_id": conversation.id})

    accumulated: list[str] = []
    try:
        async for delta in relay.chat_stream(msgs):
            accumulated.append(delta)
            yield _sse_event("delta", {"content": delta})
    except RelayError as exc:
        assistant = AiMessage(
            conversation_id=conversation.id, role="assistant",
            content="".join(accumulated) if accumulated else str(exc),
            generation_status="stopped" if accumulated else "failed",
            has_basis=bool(accumulated),
            error_message=None if accumulated else str(exc),
        )
        session.add(assistant)
        yield _sse_event("error", {"message": str(exc)})
        return

    full_text = "".join(accumulated)
    if not full_text.strip() or not _valid_citations(full_text, len(top_k)):
        error_message = (
            "模型未返回有效内容，请稍后重试或转人工咨询。"
            if not full_text.strip()
            else CITATION_MISSING_ERROR
        )
        session.add(AiMessage(
            conversation_id=conversation.id, role="assistant",
            content=error_message, generation_status="failed",
            has_basis=None, error_message=error_message,
        ))
        session.flush()
        yield _sse_event("error", {"message": error_message})
        return
    referenced_ranks = _cited_ranks(full_text)
    assistant = AiMessage(
        conversation_id=conversation.id, role="assistant",
        content=full_text, generation_status="completed",
        has_basis=True, model=settings.llm_chat_model,
    )
    session.add(assistant)
    session.flush()
    _save_citations(session, assistant.id, top_k, full_text)
    session.flush()
    session.refresh(assistant)
    conversation.updated_at = assistant.created_at  # type: ignore[attr-defined]

    all_items = [
        CitationOut(
            rank=i + 1,
            consultation_id=d.consultation_id,
            unit_name=d.unit_name,
            published_at=d.published_at,
            source_url=d.source_url,
            snippet=d.snippet,
            referenced=referenced_ranks.__contains__(i + 1),
        )
        for i, d in enumerate(top_k)
    ]
    yield _sse_event(
        "citations",
        {"items": [c.model_dump(mode="json") for c in all_items if c.referenced] or []},
    )
    yield _sse_event("done", {"has_basis": True, "transfer_hint": False})


async def _get_or_create_conv(session, question: str, student_id: int, conv_id: int | None):
    from se_course_common.errors import AppError, ErrorCode

    if conv_id is not None:
        conv = session.get(AiConversation, conv_id)
        if conv is None or conv.student_id != student_id or conv.deleted_at is not None:
            raise AppError(ErrorCode.NOT_FOUND, "会话不存在或无权访问")
        return conv
    title = question[:80] + ("…" if len(question) > 80 else "")
    conv = AiConversation(student_id=student_id, title=title)
    session.add(conv)
    session.flush()
    return conv


def _sse_event(event: str, data: dict) -> bytes:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode("utf-8")
