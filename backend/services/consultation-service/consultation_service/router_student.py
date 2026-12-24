"""学生端：提交、编辑、取消、追加、我的咨询、图片与评价／整改。

所有写接口都接受 ``Idempotency-Key``：同一学生＋同一键重复提交只返回首次结果。
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from consultation_service import service
from consultation_service.deps import (
    CurrentUserDep,
    DirectoryDep,
    IdentityDep,
    PageQuery,
    SessionDep,
    StudentDep,
)
from consultation_service.schemas import (
    CancelRequest,
    ConsultationCreateRequest,
    ConsultationUpdateRequest,
    EvaluationRequest,
    MessageRequest,
    RectificationRequest,
    ResolveRequest,
)
from consultation_service.write import write_json as _write
from se_course_common.idempotency import idempotency_key_dependency

router = APIRouter(prefix="/api/v1", tags=["student-consultation"])

IdempotencyKey = Annotated[str | None, Depends(idempotency_key_dependency)]


@router.post("/consultations", status_code=201, summary="提交咨询")
def create_consultation(
    payload: ConsultationCreateRequest,
    session: SessionDep,
    actor: StudentDep,
    identity: IdentityDep,
    directory: DirectoryDep,
    key: IdempotencyKey,
) -> JSONResponse:
    return _write(
        scope="consultation.create",
        actor_id=actor.id,
        key=key,
        payload=payload,
        action=lambda: service.create_consultation(
            session, actor=actor, payload=payload, directory=directory, identity=identity
        ),
        session=session,
        status_code=201,
    )


@router.patch("/consultations/{consultation_id}", summary="修改未受理的原文与可见范围")
def update_consultation(
    consultation_id: int,
    payload: ConsultationUpdateRequest,
    session: SessionDep,
    actor: StudentDep,
    identity: IdentityDep,
    key: IdempotencyKey,
) -> JSONResponse:
    return _write(
        scope="consultation.update",
        actor_id=actor.id,
        key=key,
        payload=payload,
        action=lambda: service.update_consultation(
            session, actor=actor, consultation_id=consultation_id, payload=payload, identity=identity
        ),
        session=session,
    )


@router.post("/consultations/{consultation_id}/cancel", summary="取消未受理的咨询")
def cancel_consultation(
    consultation_id: int,
    payload: CancelRequest,
    session: SessionDep,
    actor: StudentDep,
    key: IdempotencyKey,
) -> JSONResponse:
    return _write(
        scope="consultation.cancel",
        actor_id=actor.id,
        key=key,
        payload=payload,
        action=lambda: service.cancel_consultation(
            session, actor=actor, consultation_id=consultation_id, payload=payload
        ),
        session=session,
    )


@router.post("/consultations/{consultation_id}/messages", summary="追加文字与图片")
def add_message(
    consultation_id: int,
    payload: MessageRequest,
    session: SessionDep,
    actor: StudentDep,
    identity: IdentityDep,
    key: IdempotencyKey,
) -> JSONResponse:
    return _write(
        scope="consultation.message",
        actor_id=actor.id,
        key=key,
        payload=payload,
        action=lambda: service.add_message(
            session,
            actor=actor,
            consultation_id=consultation_id,
            payload=payload,
            identity=identity,
        ),
        session=session,
    )


@router.get("/me/consultations", summary="我的咨询分页")
def list_my_consultations(
    session: SessionDep,
    actor: StudentDep,
    params: PageQuery,
    status: Annotated[str | None, Query(description="状态筛选")] = None,
) -> dict:
    return service.list_my_consultations(session, actor=actor, params=params, status=status)


@router.get("/me/consultations/{consultation_id}", summary="我的咨询详情")
def my_detail(
    consultation_id: int,
    session: SessionDep,
    actor: StudentDep,
    identity: IdentityDep,
) -> dict:
    return service.my_detail(
        session, actor=actor, consultation_id=consultation_id, identity=identity
    )


@router.post("/consultations/{consultation_id}/evaluations", summary="首次评价")
def add_evaluation(
    consultation_id: int,
    payload: EvaluationRequest,
    session: SessionDep,
    actor: StudentDep,
    key: IdempotencyKey,
) -> JSONResponse:
    return _write(
        scope="consultation.evaluation",
        actor_id=actor.id,
        key=key,
        payload=payload,
        action=lambda: service.add_evaluation(
            session, actor=actor, consultation_id=consultation_id, payload=payload, follow_up=False
        ),
        session=session,
        status_code=201,
    )


@router.post("/consultations/{consultation_id}/evaluations/follow-up", summary="追加评价")
def add_follow_up_evaluation(
    consultation_id: int,
    payload: EvaluationRequest,
    session: SessionDep,
    actor: StudentDep,
    key: IdempotencyKey,
) -> JSONResponse:
    return _write(
        scope="consultation.evaluation.follow_up",
        actor_id=actor.id,
        key=key,
        payload=payload,
        action=lambda: service.add_evaluation(
            session, actor=actor, consultation_id=consultation_id, payload=payload, follow_up=True
        ),
        session=session,
        status_code=201,
    )


@router.post("/consultations/{consultation_id}/rectifications", summary="反馈未解决或主动整改")
def add_rectification(
    consultation_id: int,
    payload: RectificationRequest,
    session: SessionDep,
    actor: CurrentUserDep,
    directory: DirectoryDep,
    key: IdempotencyKey,
) -> JSONResponse:
    return _write(
        scope="consultation.rectification",
        actor_id=actor.id,
        key=key,
        payload=payload,
        action=lambda: service.add_rectification(
            session,
            actor=actor,
            consultation_id=consultation_id,
            payload=payload,
            directory=directory,
        ),
        session=session,
        status_code=201,
    )


@router.post("/consultations/{consultation_id}/confirm-resolved", summary="学生确认已解决")
def confirm_resolved(
    consultation_id: int,
    payload: ResolveRequest,
    session: SessionDep,
    actor: StudentDep,
    key: IdempotencyKey,
) -> JSONResponse:
    return _write(
        scope="consultation.confirm_resolved",
        actor_id=actor.id,
        key=key,
        payload=payload,
        action=lambda: service.confirm_resolved(
            session, actor=actor, consultation_id=consultation_id, payload=payload
        ),
        session=session,
    )
