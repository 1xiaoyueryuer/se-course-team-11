"""学校管理员维护目录：单位、主题、关联、工作日历与答复时限设置。

写操作与同名的只读接口共用资源路径，靠角色守卫区分权限（例如 ``POST /api/v1/units`` 只有
管理员可用，``GET /api/v1/units`` 登录即可）。这样网关按路径前缀路由时不需要为管理动作
另开前缀。写操作都要求原因（至少 4 个字符）并写审计（含 ``request_id``），接受
``Idempotency-Key`` 重复提交返回首次结果。目录只做启停用，不物理删除，避免历史咨询解析不出名称。
单位与主题使用行级乐观锁：``PATCH`` 必须携带打开编辑时读到的 ``expected_version``，与当前
``row_version`` 不一致时返回 409；实际修改或启停用都会递增版本。
"""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import JSONResponse

from directory_service import service
from directory_service.db import SCHEMA
from directory_service.deps import AdminActorDep, SessionDep
from directory_service.schemas import (
    CalendarDayOut,
    CalendarSetRequest,
    DeadlineSettingOut,
    DeadlineUpdateRequest,
    DirectoryAuditOut,
    ReasonRequest,
    TopicCreateRequest,
    TopicOut,
    TopicUnitOut,
    TopicUnitSetRequest,
    TopicUpdateRequest,
    UnitCreateRequest,
    UnitOut,
    UnitUpdateRequest,
)
from se_course_common.idempotency import idempotency_key_dependency, run_idempotent_write
from se_course_common.pagination import Page, PageParams, page_params

router = APIRouter(prefix="/api/v1", tags=["admin-directory"])

IdempotencyKey = Annotated[str | None, Depends(idempotency_key_dependency)]
PageQuery = Annotated[PageParams, Depends(page_params)]


def _write(
    *,
    scope: str,
    actor_id: int,
    key: str | None,
    payload: object,
    action,
    status_code: int,
    session,
) -> JSONResponse:
    code, body = run_idempotent_write(
        session=session,
        schema=SCHEMA,
        scope=scope,
        user_id=actor_id,
        key=key,
        payload=payload,
        action=action,
        status_code=status_code,
    )
    return JSONResponse(status_code=code, content=body)


# ---------------------------------------------------------------- 单位


@router.post("/units", response_model=UnitOut, status_code=status.HTTP_201_CREATED, summary="新增单位")
def create_unit(
    payload: UnitCreateRequest,
    session: SessionDep,
    actor: AdminActorDep,
    idempotency_key: IdempotencyKey = None,
) -> JSONResponse:
    def action() -> dict:
        unit = service.create_unit(session, actor_id=actor.id, payload=payload)
        return service.unit_view(unit).model_dump(mode="json")

    return _write(
        scope="directory.admin.create_unit",
        actor_id=actor.id,
        key=idempotency_key,
        payload=payload.model_dump(mode="json"),
        action=action,
        status_code=status.HTTP_201_CREATED,
        session=session,
    )


@router.patch("/units/{unit_id}", response_model=UnitOut, summary="修改单位")
def update_unit(
    unit_id: int,
    payload: UnitUpdateRequest,
    session: SessionDep,
    actor: AdminActorDep,
    idempotency_key: IdempotencyKey = None,
) -> JSONResponse:
    def action() -> dict:
        unit = service.update_unit(session, actor_id=actor.id, unit_id=unit_id, payload=payload)
        return service.unit_view(unit).model_dump(mode="json")

    return _write(
        scope="directory.admin.update_unit",
        actor_id=actor.id,
        key=idempotency_key,
        payload={"unit_id": unit_id, **payload.model_dump(mode="json")},
        action=action,
        status_code=status.HTTP_200_OK,
        session=session,
    )


@router.post("/units/{unit_id}/enable", response_model=UnitOut, summary="启用单位")
def enable_unit(
    unit_id: int,
    payload: ReasonRequest,
    session: SessionDep,
    actor: AdminActorDep,
    idempotency_key: IdempotencyKey = None,
) -> JSONResponse:
    return _set_unit_active(unit_id, payload, session, actor, idempotency_key, active=True)


@router.post("/units/{unit_id}/disable", response_model=UnitOut, summary="停用单位")
def disable_unit(
    unit_id: int,
    payload: ReasonRequest,
    session: SessionDep,
    actor: AdminActorDep,
    idempotency_key: IdempotencyKey = None,
) -> JSONResponse:
    return _set_unit_active(unit_id, payload, session, actor, idempotency_key, active=False)


def _set_unit_active(
    unit_id: int,
    payload: ReasonRequest,
    session,
    actor,
    idempotency_key: str | None,
    *,
    active: bool,
) -> JSONResponse:
    def action() -> dict:
        unit = service.set_unit_active(
            session, actor_id=actor.id, unit_id=unit_id, is_active=active, reason=payload.reason
        )
        return service.unit_view(unit).model_dump(mode="json")

    return _write(
        scope=f"directory.admin.{'enable' if active else 'disable'}_unit",
        actor_id=actor.id,
        key=idempotency_key,
        payload={"unit_id": unit_id, "reason": payload.reason},
        action=action,
        status_code=status.HTTP_200_OK,
        session=session,
    )


# ---------------------------------------------------------------- 主题


@router.post("/topics", response_model=TopicOut, status_code=status.HTTP_201_CREATED, summary="新增主题")
def create_topic(
    payload: TopicCreateRequest,
    session: SessionDep,
    actor: AdminActorDep,
    idempotency_key: IdempotencyKey = None,
) -> JSONResponse:
    def action() -> dict:
        topic = service.create_topic(session, actor_id=actor.id, payload=payload)
        return service.topic_view(topic).model_dump(mode="json")

    return _write(
        scope="directory.admin.create_topic",
        actor_id=actor.id,
        key=idempotency_key,
        payload=payload.model_dump(mode="json"),
        action=action,
        status_code=status.HTTP_201_CREATED,
        session=session,
    )


@router.patch("/topics/{topic_id}", response_model=TopicOut, summary="修改主题")
def update_topic(
    topic_id: int,
    payload: TopicUpdateRequest,
    session: SessionDep,
    actor: AdminActorDep,
    idempotency_key: IdempotencyKey = None,
) -> JSONResponse:
    def action() -> dict:
        topic = service.update_topic(session, actor_id=actor.id, topic_id=topic_id, payload=payload)
        return service.topic_view(topic).model_dump(mode="json")

    return _write(
        scope="directory.admin.update_topic",
        actor_id=actor.id,
        key=idempotency_key,
        payload={"topic_id": topic_id, **payload.model_dump(mode="json")},
        action=action,
        status_code=status.HTTP_200_OK,
        session=session,
    )


@router.post("/topics/{topic_id}/enable", response_model=TopicOut, summary="启用主题")
def enable_topic(
    topic_id: int,
    payload: ReasonRequest,
    session: SessionDep,
    actor: AdminActorDep,
    idempotency_key: IdempotencyKey = None,
) -> JSONResponse:
    return _set_topic_active(topic_id, payload, session, actor, idempotency_key, active=True)


@router.post("/topics/{topic_id}/disable", response_model=TopicOut, summary="停用主题")
def disable_topic(
    topic_id: int,
    payload: ReasonRequest,
    session: SessionDep,
    actor: AdminActorDep,
    idempotency_key: IdempotencyKey = None,
) -> JSONResponse:
    return _set_topic_active(topic_id, payload, session, actor, idempotency_key, active=False)


def _set_topic_active(
    topic_id: int,
    payload: ReasonRequest,
    session,
    actor,
    idempotency_key: str | None,
    *,
    active: bool,
) -> JSONResponse:
    def action() -> dict:
        topic = service.set_topic_active(
            session, actor_id=actor.id, topic_id=topic_id, is_active=active, reason=payload.reason
        )
        return service.topic_view(topic).model_dump(mode="json")

    return _write(
        scope=f"directory.admin.{'enable' if active else 'disable'}_topic",
        actor_id=actor.id,
        key=idempotency_key,
        payload={"topic_id": topic_id, "reason": payload.reason},
        action=action,
        status_code=status.HTTP_200_OK,
        session=session,
    )


# ---------------------------------------------------------------- 主题与单位关联


@router.put("/topic-units", response_model=TopicUnitOut, summary="设置主题与单位的关联")
def set_topic_unit(
    payload: TopicUnitSetRequest,
    session: SessionDep,
    actor: AdminActorDep,
    idempotency_key: IdempotencyKey = None,
) -> JSONResponse:
    def action() -> dict:
        link = service.set_topic_unit(session, actor_id=actor.id, payload=payload)
        return link.model_dump(mode="json")

    return _write(
        scope="directory.admin.set_topic_unit",
        actor_id=actor.id,
        key=idempotency_key,
        payload=payload.model_dump(mode="json"),
        action=action,
        status_code=status.HTTP_200_OK,
        session=session,
    )


# ---------------------------------------------------------------- 工作日历


@router.put("/calendar/{day}", response_model=CalendarDayOut, summary="设置某天是否为工作日")
def set_calendar_day(
    day: date,
    payload: CalendarSetRequest,
    session: SessionDep,
    actor: AdminActorDep,
    idempotency_key: IdempotencyKey = None,
) -> JSONResponse:
    def action() -> dict:
        result = service.set_calendar_day(session, actor_id=actor.id, day=day, payload=payload)
        return result.model_dump(mode="json")

    return _write(
        scope="directory.admin.set_calendar_day",
        actor_id=actor.id,
        key=idempotency_key,
        payload={"date": day.isoformat(), **payload.model_dump(mode="json")},
        action=action,
        status_code=status.HTTP_200_OK,
        session=session,
    )


@router.post("/calendar/{day}/reset", response_model=CalendarDayOut, summary="恢复某天的默认规则")
def reset_calendar_day(
    day: date,
    payload: ReasonRequest,
    session: SessionDep,
    actor: AdminActorDep,
    idempotency_key: IdempotencyKey = None,
) -> JSONResponse:
    def action() -> dict:
        service.reset_calendar_day(session, actor_id=actor.id, day=day, reason=payload.reason)
        return service.calendar_snapshot(None, day)

    return _write(
        scope="directory.admin.reset_calendar_day",
        actor_id=actor.id,
        key=idempotency_key,
        payload={"date": day.isoformat(), "reason": payload.reason},
        action=action,
        status_code=status.HTTP_200_OK,
        session=session,
    )


# ---------------------------------------------------------------- 答复时限设置


@router.put("/deadline-settings", response_model=DeadlineSettingOut, summary="调整答复时限工作日数")
def update_deadline_settings(
    payload: DeadlineUpdateRequest,
    session: SessionDep,
    actor: AdminActorDep,
    idempotency_key: IdempotencyKey = None,
) -> JSONResponse:
    def action() -> dict:
        setting = service.update_deadline(session, actor_id=actor.id, payload=payload)
        return setting.model_dump(mode="json")

    return _write(
        scope="directory.admin.update_deadline",
        actor_id=actor.id,
        key=idempotency_key,
        payload=payload.model_dump(mode="json"),
        action=action,
        status_code=status.HTTP_200_OK,
        session=session,
    )


# ---------------------------------------------------------------- 审计


@router.get("/directory-audits", response_model=Page[DirectoryAuditOut], summary="目录变更审计")
def list_directory_audits(
    session: SessionDep,
    actor: AdminActorDep,
    params: PageQuery,
    entity_type: Annotated[
        str | None,
        Query(pattern=r"^(unit|topic|topic_unit|calendar|deadline)$", description="对象类型"),
    ] = None,
    entity_id: int | None = None,
) -> dict:
    return service.list_audits(
        session, params=params, entity_type=entity_type, entity_id=entity_id
    )
