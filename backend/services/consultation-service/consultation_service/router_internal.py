"""内部接口：供通知服务读取超时清单、写自动督办与消费 outbox。

只允许持 ``X-Internal-Token`` 的服务调用，网关不代理 ``/internal/*``；返回体不含电话、
学号与内部记录正文。超时督办仍由 consultation-service 拥有状态机与业务记录。
"""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

from consultation_service import service
from consultation_service.analytics import analytics_projection, supervision_analytics_projection
from consultation_service.deps import InternalDep, PageQuery, SessionDep
from consultation_service.schemas import AutoSupervisionRequest

router = APIRouter(prefix="/internal", tags=["internal"])


@router.get("/consultations/public-projections", summary="公开投影列表（内部，供 AI 检索）")
def public_projections(
    session: SessionDep,
    _: InternalDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict:
    return {"items": service.list_public_projections(session, limit=limit)}


@router.get("/consultations/due", summary="阶段超时清单（内部）")
def due_consultations(
    session: SessionDep,
    _: InternalDep,
    at: datetime | None = Query(
        default=None, description="判定时刻（RFC3339）；缺省服务端当前时刻"
    ),
    rule_version: int | None = Query(default=None, ge=1, description="时限规则版本"),
    limit: int = Query(default=100, ge=1, le=500),
    after_id: int = Query(default=0, ge=0, description="只返回咨询 ID 大于该值的条目"),
) -> dict:
    return service.due_consultations(
        session,
        at=at,
        rule_version=rule_version,
        limit=limit,
        after_id=after_id,
    )


@router.post("/supervisions", summary="超时转督办中并记录自动督办（内部）")
def auto_supervision(
    payload: AutoSupervisionRequest, session: SessionDep, _: InternalDep
) -> JSONResponse:
    result = service.auto_supervise(
        session,
        consultation_id=payload.consultation_id,
        stage_no=payload.stage_no,
        rule_version=payload.rule_version,
        at=payload.at,
    )
    return JSONResponse(status_code=201 if result["created"] else 200, content=result)


@router.get("/consultations/{consultation_id}/public-projection", summary="公开投影（内部）")
def public_projection(
    consultation_id: int, session: SessionDep, _: InternalDep
) -> dict:
    return service.public_projection(session, consultation_id)


@router.get("/analytics/projection", summary="统计投影（内部）")
def report_source(session: SessionDep, _: InternalDep, params: PageQuery) -> dict:
    return analytics_projection(session, params)


@router.get("/analytics/supervisions", summary="督办统计投影（内部）")
def supervision_report_source(session: SessionDep, _: InternalDep, params: PageQuery) -> dict:
    return supervision_analytics_projection(session, params)


@router.get("/outbox/events", summary="notification 待消费 outbox 事件（内部）")
def pending_outbox_events(
    session: SessionDep,
    _: InternalDep,
    limit: int = Query(default=100, ge=1, le=500),
) -> dict:
    return service.pending_outbox_events(session, limit=limit)


@router.post("/outbox/events/{event_id}/ack", summary="确认 notification 已消费 outbox 事件")
def ack_outbox_event(event_id: int, session: SessionDep, _: InternalDep) -> dict:
    return service.ack_outbox_event(session, event_id=event_id)
