"""公开大厅与常见问题：只读公开版本，不暴露身份、学号、电话与内部记录。"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from consultation_service import service
from consultation_service.deps import (
    AdminActorDep,
    CurrentUserDep,
    IdentityDep,
    PageQuery,
    SessionDep,
    StaffDep,
)
from consultation_service.schemas import FaqDecisionRequest, FaqNominationRequest
from consultation_service.write import write_json
from se_course_common.idempotency import idempotency_key_dependency

router = APIRouter(prefix="/api/v1", tags=["consultation-public"])

IdempotencyKey = Annotated[str | None, Depends(idempotency_key_dependency)]


@router.get("/public/consultations", summary="公开厅列表")
def list_public(
    session: SessionDep,
    identity: IdentityDep,
    params: PageQuery,
    keyword: Annotated[str | None, Query(description="按公开正文或最终答复搜索")] = None,
    type: Annotated[str | None, Query(description="咨询类型")] = None,
    topic_id: Annotated[int | None, Query(gt=0, description="主题筛选")] = None,
    unit_id: Annotated[int | None, Query(gt=0, description="单位筛选")] = None,
    tab: Annotated[str, Query(description="all 或 faq")] = "all",
) -> dict:
    return service.list_public(
        session,
        identity=identity,
        params=params,
        keyword=keyword,
        type=type,
        topic_id=topic_id,
        unit_id=unit_id,
        tab=tab,
    )


@router.get("/public/consultations/{consultation_id}", summary="公开厅详情")
def public_detail(consultation_id: int, session: SessionDep, identity: IdentityDep) -> dict:
    return service.public_detail(session, identity=identity, consultation_id=consultation_id)


@router.get("/faq", summary="常见问题列表")
def list_faq(session: SessionDep, identity: IdentityDep, params: PageQuery) -> dict:
    return service.list_faq(session, identity=identity, params=params)


@router.post("/faq/nominations", status_code=201, summary="提出常见问题标记申请")
def nominate_faq(
    payload: FaqNominationRequest,
    session: SessionDep,
    actor: StaffDep,
    key: IdempotencyKey,
) -> JSONResponse:
    return write_json(
        session=session,
        scope="faq.nominate",
        actor_id=actor.id,
        key=key,
        payload=payload,
        action=lambda: service.nominate_faq(session, actor=actor, payload=payload),
        status_code=201,
    )


@router.get("/faq/nominations", summary="常见问题标记申请列表")
def list_nominations(
    session: SessionDep,
    actor: CurrentUserDep,
    params: PageQuery,
    status: Annotated[str | None, Query(description="pending／approved／rejected")] = None,
) -> dict:
    return service.list_nominations(session, actor=actor, params=params, status=status)


@router.patch("/faq/nominations/{nomination_id}", summary="审批常见问题标记")
def decide_nomination(
    nomination_id: int,
    payload: FaqDecisionRequest,
    session: SessionDep,
    actor: AdminActorDep,
    key: IdempotencyKey,
) -> JSONResponse:
    return write_json(
        session=session,
        scope="faq.decide",
        actor_id=actor.id,
        key=key,
        payload=payload,
        action=lambda: service.decide_nomination(
            session, actor=actor, nomination_id=nomination_id, payload=payload
        ),
    )
