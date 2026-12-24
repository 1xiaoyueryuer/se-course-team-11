"""学校管理员：全部咨询检索与手动分派、改派、直接更新、关闭、作废。

管理员动作区分“已认领”与“未认领”：未认领可直接更新或关闭，已认领改派需走改派接口；
所有动作都要求原因并写审计与时间线。
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from consultation_service import service
from consultation_service.deps import AdminActorDep, DirectoryDep, IdentityDep, PageQuery, SessionDep
from consultation_service.schemas import (
    AdminAssignRequest,
    AdminCloseRequest,
    AdminDirectUpdateRequest,
    AdminVoidRequest,
)
from consultation_service.write import write_json
from se_course_common.idempotency import idempotency_key_dependency

router = APIRouter(prefix="/api/v1", tags=["admin-consultation"])

IdempotencyKey = Annotated[str | None, Depends(idempotency_key_dependency)]


@router.get("/admin/consultations", summary="全部咨询列表")
def list_admin_consultations(
    session: SessionDep,
    actor: AdminActorDep,
    params: PageQuery,
    status: Annotated[str | None, Query(description="状态筛选")] = None,
    unit_id: Annotated[int | None, Query(gt=0, description="单位筛选")] = None,
    unclaimed: Annotated[bool, Query(description="只看未认领")] = False,
) -> dict:
    return service.list_admin_consultations(
        session, actor=actor, params=params, status=status, unit_id=unit_id, unclaimed=unclaimed
    )


@router.get("/admin/consultations/{consultation_id:int}", summary="管理员查看单条咨询完整详情")
def admin_consultation_detail(
    consultation_id: int,
    session: SessionDep,
    actor: AdminActorDep,
    identity: IdentityDep,
) -> dict:
    return service.admin_detail(
        session, actor=actor, consultation_id=consultation_id, identity=identity
    )


@router.post("/admin/consultations/{consultation_id}/assign", summary="分派未认领咨询")
def assign(
    consultation_id: int,
    payload: AdminAssignRequest,
    session: SessionDep,
    actor: AdminActorDep,
    identity: IdentityDep,
    directory: DirectoryDep,
    key: IdempotencyKey,
) -> JSONResponse:
    return write_json(
        session=session,
        scope="consultation.assign",
        actor_id=actor.id,
        key=key,
        payload=payload,
        action=lambda: service.assign(
            session,
            actor=actor,
            consultation_id=consultation_id,
            payload=payload,
            identity=identity,
            directory=directory,
            reassign=False,
        ),
    )


@router.post("/admin/consultations/{consultation_id}/reassign", summary="改派已认领咨询")
def reassign(
    consultation_id: int,
    payload: AdminAssignRequest,
    session: SessionDep,
    actor: AdminActorDep,
    identity: IdentityDep,
    directory: DirectoryDep,
    key: IdempotencyKey,
) -> JSONResponse:
    return write_json(
        session=session,
        scope="consultation.reassign",
        actor_id=actor.id,
        key=key,
        payload=payload,
        action=lambda: service.assign(
            session,
            actor=actor,
            consultation_id=consultation_id,
            payload=payload,
            identity=identity,
            directory=directory,
            reassign=True,
        ),
    )


@router.post("/admin/consultations/{consultation_id}/direct-update", summary="直接更新未认领咨询")
def direct_update(
    consultation_id: int,
    payload: AdminDirectUpdateRequest,
    session: SessionDep,
    actor: AdminActorDep,
    key: IdempotencyKey,
) -> JSONResponse:
    return write_json(
        session=session,
        scope="consultation.direct_update",
        actor_id=actor.id,
        key=key,
        payload=payload,
        action=lambda: service.direct_update(
            session, actor=actor, consultation_id=consultation_id, payload=payload
        ),
    )


@router.post("/admin/consultations/{consultation_id}/direct-close", summary="直接关闭咨询")
def direct_close(
    consultation_id: int,
    payload: AdminCloseRequest,
    session: SessionDep,
    actor: AdminActorDep,
    key: IdempotencyKey,
) -> JSONResponse:
    return write_json(
        session=session,
        scope="consultation.direct_close",
        actor_id=actor.id,
        key=key,
        payload=payload,
        action=lambda: service.direct_close(
            session, actor=actor, consultation_id=consultation_id, payload=payload
        ),
    )


@router.post("/admin/consultations/{consultation_id}/void", summary="作废咨询")
def void_consultation(
    consultation_id: int,
    payload: AdminVoidRequest,
    session: SessionDep,
    actor: AdminActorDep,
    key: IdempotencyKey,
) -> JSONResponse:
    return write_json(
        session=session,
        scope="consultation.void",
        actor_id=actor.id,
        key=key,
        payload=payload,
        action=lambda: service.void_consultation(
            session, actor=actor, consultation_id=consultation_id, payload=payload
        ),
    )
