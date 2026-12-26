"""只从咨询服务的内部接口读取统计事实。"""

from datetime import date
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, PositiveInt
from sqlalchemy import text
from sqlalchemy.orm import Session

from analytics_service.db import projection, supervision_projection
from se_course_common.errors import AppError, ErrorCode
from se_course_common.internal import InternalClient
from se_course_common.pagination import MAX_PAGE_SIZE, Page

Status = Literal["pending", "processing", "supervising", "closed", "cancelled"]
Rating = Annotated[int, Field(ge=1, le=5)]
TriggerType = Literal["timeout"]
SupervisionStatus = Literal["open", "resolved"]


class Fact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: PositiveInt
    status: Status
    unit_id: PositiveInt
    unit_name: str
    topic_id: PositiveInt
    topic_name: str
    created_at: AwareDatetime
    closed_at: AwareDatetime | None
    first_reply_at: AwareDatetime | None
    first_reply_due: date | None
    initial_rating: Rating | None
    initial_at: AwareDatetime | None
    follow_up_rating: Rating | None
    follow_up_at: AwareDatetime | None


class SupervisionFact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: PositiveInt
    consultation_id: PositiveInt
    unit_id: PositiveInt
    unit_name: str
    topic_id: PositiveInt
    topic_name: str
    trigger_type: TriggerType
    rule_version: PositiveInt
    stage_no: Annotated[int, Field(ge=1)]
    due_at: date
    status: SupervisionStatus
    created_at: AwareDatetime
    resolved_at: AwareDatetime | None


def _sync_pages(
    session: Session,
    client: InternalClient,
    *,
    path: str,
    model: type[Fact] | type[SupervisionFact],
    table,
    label: str,
) -> None:
    page = 1
    last_id = 0
    remaining = None
    while remaining is None or remaining > 0:
        try:
            payload = client.get_json(
                path,
                params={"page": page, "page_size": MAX_PAGE_SIZE},
            )
            batch = Page[model].model_validate(payload)
        except ValueError as exc:
            raise AppError(ErrorCode.SERVICE_UNAVAILABLE, f"{label}数据格式异常") from exc

        # 固定首批总数，翻页期间新增的记录留待下次刷新。
        if remaining is None:
            remaining = batch.total
        size = min(remaining, MAX_PAGE_SIZE)
        rows = batch.items[:size]
        if batch.page != page or batch.page_size != MAX_PAGE_SIZE or len(rows) != size:
            raise AppError(ErrorCode.SERVICE_UNAVAILABLE, f"{label}数据不完整，请刷新重试")
        for row in rows:
            if row.id <= last_id:
                raise AppError(ErrorCode.SERVICE_UNAVAILABLE, f"{label}分页顺序异常")
            last_id = row.id
        if rows:
            session.execute(table.insert(), [row.model_dump() for row in rows])
        page += 1
        remaining -= size


def refresh_projection(session: Session, client: InternalClient) -> None:
    """课程规模下按需全量刷新。锁只串行化统计写入，任一页失败时整次回滚。"""
    session.execute(
        text(
            "LOCK TABLE analytics.consultation_projection, "
            "analytics.supervision_projection IN SHARE ROW EXCLUSIVE MODE"
        )
    )
    session.execute(projection.delete())
    session.execute(supervision_projection.delete())
    _sync_pages(
        session,
        client,
        path="/internal/analytics/projection",
        model=Fact,
        table=projection,
        label="咨询统计",
    )
    _sync_pages(
        session,
        client,
        path="/internal/analytics/supervisions",
        model=SupervisionFact,
        table=supervision_projection,
        label="督办统计",
    )
