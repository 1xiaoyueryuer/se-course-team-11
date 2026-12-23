"""目录查询接口（登录用户可用）：单位、主题、关联、工作日历与时限设置。

学生填单时用它们选择受理单位与主题；单位端与管理端也用同一份数据，避免各自维护副本。
停用的目录默认不返回，需要查看历史条目的管理端可显式传 ``include_inactive=true``。
"""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from directory_service import service
from directory_service.deps import CurrentUserDep, SessionDep
from directory_service.schemas import (
    CalendarWindowOut,
    DeadlineSettingsOut,
    Kind,
    TopicOut,
    TopicUnitOut,
    UnitOut,
)
from se_course_common.pagination import Page, PageParams, page_params

router = APIRouter(prefix="/api/v1", tags=["directory"])

PageQuery = Annotated[PageParams, Depends(page_params)]


@router.get("/units", response_model=Page[UnitOut], summary="受理单位／学院列表")
def list_units(
    session: SessionDep,
    current: CurrentUserDep,
    params: PageQuery,
    include_inactive: bool = False,
    kind: Annotated[Kind | None, Query(description="department 部门 / college 学院")] = None,
    q: Annotated[str | None, Query(max_length=64, description="按名称或编码模糊查")] = None,
) -> dict:
    return service.list_units(
        session,
        params=params,
        include_inactive=include_inactive,
        kind=kind,
        keyword=q,
    )


@router.get("/units/{unit_id}", response_model=UnitOut, summary="单位详情")
def get_unit(unit_id: int, session: SessionDep, current: CurrentUserDep) -> UnitOut:
    return service.unit_view(service.get_unit(session, unit_id))


@router.get("/topics", response_model=Page[TopicOut], summary="咨询主题列表")
def list_topics(
    session: SessionDep,
    current: CurrentUserDep,
    params: PageQuery,
    include_inactive: bool = False,
    q: Annotated[str | None, Query(max_length=64, description="按名称或编码模糊查")] = None,
) -> dict:
    return service.list_topics(
        session, params=params, include_inactive=include_inactive, keyword=q
    )


@router.get("/topics/{topic_id}", response_model=TopicOut, summary="主题详情")
def get_topic(topic_id: int, session: SessionDep, current: CurrentUserDep) -> TopicOut:
    return service.topic_view(service.get_topic(session, topic_id))


@router.get("/topic-units", response_model=Page[TopicUnitOut], summary="主题与单位的关联")
def list_topic_units(
    session: SessionDep,
    current: CurrentUserDep,
    params: PageQuery,
    topic_id: int | None = None,
    unit_id: int | None = None,
    include_inactive: bool = False,
) -> dict:
    return service.list_topic_units(
        session,
        params=params,
        topic_id=topic_id,
        unit_id=unit_id,
        include_inactive=include_inactive,
    )


@router.get("/calendar", response_model=CalendarWindowOut, summary="工作日历（含节假日例外）")
def get_calendar(
    session: SessionDep,
    current: CurrentUserDep,
    start: Annotated[date, Query(description="开始日期，ISO 8601（含当天）")],
    end: Annotated[date, Query(description="结束日期，ISO 8601（含当天），区间最长 366 天")],
) -> CalendarWindowOut:
    return service.calendar_window(session, start=start, end=end)


@router.get(
    "/deadline-settings",
    response_model=DeadlineSettingsOut,
    summary="答复时限设置（当前版本与历史）",
)
def get_deadline_settings(session: SessionDep, current: CurrentUserDep) -> DeadlineSettingsOut:
    return service.deadline_settings(session)
