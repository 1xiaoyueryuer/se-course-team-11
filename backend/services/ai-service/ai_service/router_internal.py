"""智能问答内部接口：索引消费与刷新。

所有端点以 ``/internal/ai`` 为前缀，经内部令牌鉴权；网关不代理 ``/internal/*``，
调用由其他服务或内部管理触发。
"""

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import select

from ai_service.deps import InternalDep, SessionDep
from ai_service.models import IndexEvent, KnowledgeDocument
from ai_service.retrieval import registry
from ai_service.schemas import PublicationChangedRequest

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/internal/ai", tags=["internal"])


@router.post("/index/publication-changed", summary="公开版本变更或失效（幂等）")
def on_publication_changed(
    body: PublicationChangedRequest,
    session: SessionDep,
    _token: InternalDep,
):
    """消费 consultation-service 的公开版本变更事件。

    事件 ID 去重（幂等）；``upsert`` 在 ``knowledge_documents`` 创建/更新
    platform_public 文档；``invalidate`` 将对应文档标记 is_active=False。
    """
    # 幂等
    existing = session.scalar(select(IndexEvent).where(IndexEvent.event_id == body.event_id))
    if existing is not None:
        return {"status": "duplicate", "event_id": body.event_id}

    event = IndexEvent(
        event_id=body.event_id,
        action=body.action,
        consultation_id=body.consultation_id,
        payload=body.model_dump(mode="json"),
        processed_at=datetime.now(timezone.utc),
    )
    session.add(event)

    if body.action == "invalidate":
        docs = session.scalars(
            select(KnowledgeDocument).where(
                KnowledgeDocument.consultation_id == str(body.consultation_id),
                KnowledgeDocument.source_type == "platform_public",
                KnowledgeDocument.is_active.is_(True),
            )
        ).all()
        for doc in docs:
            doc.is_active = False
        logger.info(
            "索引失效：consultation_id=%s，disable %d docs", body.consultation_id, len(docs)
        )

    elif body.action == "upsert":
        assert body.doc_type is not None, "upsert 必须指定 doc_type"
        # 旧版本立即失效，查询与来源解析只看当前最新公开版本（F06 架构方案 §4）。
        stale = session.scalars(
            select(KnowledgeDocument).where(
                KnowledgeDocument.consultation_id == str(body.consultation_id),
                KnowledgeDocument.source_type == "platform_public",
                KnowledgeDocument.version != body.version,
                KnowledgeDocument.is_active.is_(True),
            )
        ).all()
        for doc in stale:
            doc.is_active = False
        existing_doc = session.scalars(
            select(KnowledgeDocument).where(
                KnowledgeDocument.source_type == "platform_public",
                KnowledgeDocument.consultation_id == str(body.consultation_id),
                KnowledgeDocument.version == body.version,
            )
        ).first()
        if existing_doc is not None:
            existing_doc.question_text = body.question_text
            existing_doc.reply_text = body.reply_text
            existing_doc.index_text = _build_index_text(body.question_text, body.reply_text, "")
            existing_doc.published_at = body.published_at
            existing_doc.unit_name = body.unit_name
            existing_doc.source_url = body.source_url
            existing_doc.is_active = True
        else:
            idx_text = _build_index_text(body.question_text, body.reply_text, "")
            doc = KnowledgeDocument(
                source_type="platform_public",
                doc_type=body.doc_type,
                consultation_id=body.consultation_id,
                version=body.version,
                unit_name=body.unit_name,
                title=_title(body.question_text),
                question_text=body.question_text,
                reply_text=body.reply_text,
                index_text=idx_text,
                published_at=body.published_at,
                source_url=body.source_url,
                content_hash=_hash(idx_text),
                is_active=True,
            )
            session.add(doc)
        logger.info("索引更新：consultation_id=%s", body.consultation_id)

    session.flush()
    # 同步刷新进程内检索快照，避免公开版本变更后 AI 仍引用旧文本（QN-04）。
    registry.load(session)
    return {"status": "ok", "event_id": body.event_id}


@router.post("/index/refresh", summary="重建全量检索索引")
def refresh_index(session: SessionDep, _token: InternalDep):
    """管理员手动触发：从 DB 全量重载 retrieval 索引（导入或失改后使用）。"""

    count = registry.load(session)
    return {"status": "ok", "document_count": count}


def _build_index_text(question: str, reply: str, followup: str) -> str:
    parts = [question, followup, reply]
    return "\n\n".join(p for p in parts if p)


def _title(text: str) -> str:
    return (text or "").strip().replace("\n", " ")[:80]


def _hash(text: str) -> str:
    import hashlib
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
