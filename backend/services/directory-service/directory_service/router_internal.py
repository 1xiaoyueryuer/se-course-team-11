"""内部接口：供其他服务（咨询、通知、分析、AI）按整数 ID 取目录事实。

只凭 ``X-Internal-Token`` 访问，网关不代理 ``/internal/*``；返回最小字段，不含管理端字段。
"""

from datetime import date

from fastapi import APIRouter, Query

from directory_service import service
from directory_service.deps import InternalDep, SessionDep
from directory_service.schemas import (
    CalendarWindowOut,
    DeadlineSettingsOut,
    TopicProjectionOut,
    TopicUnitProjectionOut,
    UnitProjectionOut,
)

router = APIRouter(prefix="/internal", tags=["internal"])


@router.get("/units/{unit_id}", response_model=UnitProjectionOut, summary="单位事实")
def unit_projection(unit_id: int, session: SessionDep, internal: InternalDep) -> UnitProjectionOut:
    return service.projection_unit(session, unit_id)


@router.get("/topics/{topic_id}", response_model=TopicProjectionOut, summary="主题事实")
def topic_projection(
    topic_id: int, session: SessionDep, internal: InternalDep
) -> TopicProjectionOut:
    return service.projection_topic(session, topic_id)


@router.get(
    "/topic-units/{topic_id}/{unit_id}",
    response_model=TopicUnitProjectionOut,
    summary="主题与单位是否已关联",
)
def topic_unit_projection(
    topic_id: int, unit_id: int, session: SessionDep, internal: InternalDep
) -> TopicUnitProjectionOut:
    return service.get_topic_unit_state(session, topic_id, unit_id)


@router.get("/calendar", response_model=CalendarWindowOut, summary="工作日历（内部）")
def calendar(
    session: SessionDep,
    internal: InternalDep,
    start: date = Query(description="开始日期，ISO 8601（含当天）"),
    end: date = Query(description="结束日期，ISO 8601（含当天），区间最长 366 天"),
) -> CalendarWindowOut:
    return service.calendar_window(session, start=start, end=end)


@router.get(
    "/deadline-settings", response_model=DeadlineSettingsOut, summary="答复时限设置（内部）"
)
def deadline_settings(session: SessionDep, internal: InternalDep) -> DeadlineSettingsOut:
    return service.deadline_settings(session)
