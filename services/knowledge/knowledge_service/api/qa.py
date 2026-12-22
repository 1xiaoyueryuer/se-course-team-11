from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse
from sqlalchemy import distinct, func, or_, select
from sqlalchemy.orm import Session

from knowledge_service.api.deps import get_current_account
from knowledge_service.config import get_settings
from knowledge_service.db import get_db
from knowledge_service.models import KnowledgeQa, KnowledgeQaImage
from knowledge_service.schemas import (
    QaCoreOut,
    QaDetailOut,
    QaEventOut,
    QaImageOut,
    QaListItemOut,
    QaListOut,
    QaStatsOut,
    StatusCountsOut,
    UnitCountOut,
)
from se_course_common.errors import AppError, ErrorCode

EXCERPT_LENGTH = 120

router = APIRouter(
    prefix="/knowledge",
    tags=["knowledge"],
    dependencies=[Depends(get_current_account)],
)


def _excerpt(value: str | None) -> str | None:
    if value is None:
        return None
    return value[:EXCERPT_LENGTH]


def _item_out(qa: KnowledgeQa) -> QaListItemOut:
    return QaListItemOut(
        id=qa.id,
        consultation_id=qa.consultation_id,
        unit_name=qa.unit_name,
        question_excerpt=_excerpt(qa.question) or "",
        answer_excerpt=_excerpt(qa.answer),
        status=qa.status,
        asked_at=qa.asked_at,
        answered_at=qa.answered_at,
        event_count=qa.event_count,
        image_count=qa.image_count,
        collected_at=qa.collected_at,
    )


@router.get("/qa", response_model=QaListOut)
def list_qa(
    unit_name: str | None = Query(default=None, max_length=100),
    status: Literal["submitted", "replied", "closed"] | None = Query(default=None),
    keyword: str | None = Query(default=None, max_length=200),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=50),
    sort: Literal["latest", "oldest"] = Query(default="latest"),
    db: Session = Depends(get_db),
) -> QaListOut:
    conditions = []
    if unit_name is not None:
        conditions.append(KnowledgeQa.unit_name == unit_name)
    if status is not None:
        conditions.append(KnowledgeQa.status == status)
    cleaned_keyword = (keyword or "").strip()
    if cleaned_keyword:
        pattern = f"%{cleaned_keyword}%"
        conditions.append(
            or_(KnowledgeQa.question.ilike(pattern), KnowledgeQa.answer.ilike(pattern))
        )

    stmt = select(KnowledgeQa).where(*conditions)
    if sort == "oldest":
        stmt = stmt.order_by(KnowledgeQa.asked_at.asc().nulls_last(), KnowledgeQa.id.asc())
    else:
        stmt = stmt.order_by(KnowledgeQa.asked_at.desc().nulls_last(), KnowledgeQa.id.desc())

    total = db.scalar(select(func.count(KnowledgeQa.id)).where(*conditions)) or 0
    rows = db.scalars(stmt.offset((page - 1) * page_size).limit(page_size)).all()
    return QaListOut(
        items=[_item_out(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/stats", response_model=QaStatsOut)
def stats(db: Session = Depends(get_db)) -> QaStatsOut:
    total = db.scalar(select(func.count(KnowledgeQa.id))) or 0
    unit_count = db.scalar(select(func.count(distinct(KnowledgeQa.unit_name))) ) or 0
    image_count = db.scalar(select(func.coalesce(func.sum(KnowledgeQa.image_count), 0))) or 0
    status_counts = StatusCountsOut()
    for value, count in db.execute(
        select(KnowledgeQa.status, func.count(KnowledgeQa.id)).group_by(KnowledgeQa.status)
    ).all():
        setattr(status_counts, value, count)
    earliest = db.scalar(select(func.min(KnowledgeQa.asked_at)))
    latest = db.scalar(select(func.max(KnowledgeQa.asked_at)))
    units = [
        UnitCountOut(unit_name=name, count=count)
        for name, count in db.execute(
            select(KnowledgeQa.unit_name, func.count(KnowledgeQa.id))
            .group_by(KnowledgeQa.unit_name)
            .order_by(func.count(KnowledgeQa.id).desc(), KnowledgeQa.unit_name.asc())
        ).all()
    ]
    return QaStatsOut(
        total=total,
        unit_count=unit_count,
        image_count=image_count,
        status_counts=status_counts,
        earliest_asked_at=earliest,
        latest_asked_at=latest,
        units=units,
    )


@router.get("/qa/{qa_id}", response_model=QaDetailOut)
def get_qa(qa_id: int, db: Session = Depends(get_db)) -> QaDetailOut:
    qa = db.scalar(select(KnowledgeQa).where(KnowledgeQa.id == qa_id))
    if qa is None:
        raise AppError(ErrorCode.NOT_FOUND, "问答记录不存在")
    return QaDetailOut(
        qa=QaCoreOut(
            id=qa.id,
            consultation_id=qa.consultation_id,
            unit_name=qa.unit_name,
            question=qa.question,
            answer=qa.answer,
            status=qa.status,
            asked_at=qa.asked_at,
            answered_at=qa.answered_at,
            source_url=qa.source_url,
            collected_at=qa.collected_at,
            event_count=qa.event_count,
            image_count=qa.image_count,
        ),
        events=[
            QaEventOut(
                id=event.id,
                seq=event.seq,
                status_code=event.status_code,
                status_text=event.status_text,
                occurred_at=event.occurred_at,
                unit_label=event.unit_label,
                unit_name=event.unit_name,
                content_label=event.content_label,
                content=event.content,
                images=[
                    QaImageOut(
                        id=image.id,
                        original_name=image.original_name,
                        mime=image.mime,
                        byte_size=image.byte_size,
                    )
                    for image in event.images
                ],
            )
            for event in qa.events
        ],
    )


@router.get("/qa/{qa_id}/images/{image_id}")
def get_qa_image(qa_id: int, image_id: int, db: Session = Depends(get_db)) -> FileResponse:
    image = db.scalar(
        select(KnowledgeQaImage).where(
            KnowledgeQaImage.id == image_id, KnowledgeQaImage.qa_id == qa_id
        )
    )
    if image is None:
        raise AppError(ErrorCode.NOT_FOUND, "图片不存在")
    root = Path(get_settings().upload_dir).resolve()
    path = (root / image.storage_path).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise AppError(ErrorCode.NOT_FOUND, "图片不存在")
    return FileResponse(
        path,
        media_type=image.mime,
        headers={
            "Content-Disposition": "inline",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
