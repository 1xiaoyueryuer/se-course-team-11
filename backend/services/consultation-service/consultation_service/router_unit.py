"""单位端：本单位工作台、认领、转办、补齐、进展、答复、联系记录与关闭。

所有写接口都要求原因（除阶段进展、补齐与答复按规则不要求）并写时间线；
``Idempotency-Key`` 重复提交返回首次结果。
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
    StaffDep,
)
from consultation_service.schemas import (
    ClaimRequest,
    CloseRequest,
    ContactRecordRequest,
    FinalReplyRequest,
    ProgressRequest,
    SupplementRequest,
    TransferRequest,
    WithdrawReplyRequest,
)
from consultation_service.write import write_json
from se_course_common.idempotency import idempotency_key_dependency

router = APIRouter(prefix="/api/v1", tags=["unit-consultation"])

IdempotencyKey = Annotated[str | None, Depends(idempotency_key_dependency)]


@router.get("/unit/consultations", summary="本单位咨询列表")
def list_unit_consultations(
    session: SessionDep,
    actor: StaffDep,
    params: PageQuery,
    status: Annotated[str | None, Query(description="状态筛选")] = None,
    keyword: Annotated[str | None, Query(description="按正文或主题搜索")] = None,
    mine: Annotated[bool, Query(description="只看我认领的")] = False,
) -> dict:
    return service.list_unit_consultations(
        session, actor=actor, params=params, status=status, keyword=keyword, mine=mine
    )


@router.get("/unit/consultations/{consultation_id}", summary="本单位咨询详情")
def unit_detail(
    consultation_id: int,
    session: SessionDep,
    actor: CurrentUserDep,
    identity: IdentityDep,
) -> dict:
    return service.unit_detail(
        session, actor=actor, consultation_id=consultation_id, identity=identity
    )


@router.post("/consultations/{consultation_id}/claim", summary="认领咨询")
def claim(
    consultation_id: int,
    payload: ClaimRequest,
    session: SessionDep,
    actor: StaffDep,
    directory: DirectoryDep,
    key: IdempotencyKey,
) -> JSONResponse:
    return write_json(
        session=session,
        scope="consultation.claim",
        actor_id=actor.id,
        key=key,
        payload=payload,
        action=lambda: service.claim(
            session, actor=actor, consultation_id=consultation_id, payload=payload, directory=directory
        ),
    )


@router.post("/consultations/{consultation_id}/transfer", summary="转办给本单位其他经办人")
def transfer(
    consultation_id: int,
    payload: TransferRequest,
    session: SessionDep,
    actor: CurrentUserDep,
    identity: IdentityDep,
    directory: DirectoryDep,
    key: IdempotencyKey,
) -> JSONResponse:
    return write_json(
        session=session,
        scope="consultation.transfer",
        actor_id=actor.id,
        key=key,
        payload=payload,
        action=lambda: service.transfer(
            session,
            actor=actor,
            consultation_id=consultation_id,
            payload=payload,
            identity=identity,
            directory=directory,
        ),
    )


@router.post("/consultations/{consultation_id}/supplement-request", summary="退回补充")
def supplement_request(
    consultation_id: int,
    payload: SupplementRequest,
    session: SessionDep,
    actor: CurrentUserDep,
    key: IdempotencyKey,
) -> JSONResponse:
    return write_json(
        session=session,
        scope="consultation.supplement",
        actor_id=actor.id,
        key=key,
        payload=payload,
        action=lambda: service.supplement_request(
            session, actor=actor, consultation_id=consultation_id, payload=payload
        ),
    )


@router.post("/consultations/{consultation_id}/progress", summary="发布阶段进展")
def publish_progress(
    consultation_id: int,
    payload: ProgressRequest,
    session: SessionDep,
    actor: CurrentUserDep,
    directory: DirectoryDep,
    key: IdempotencyKey,
) -> JSONResponse:
    return write_json(
        session=session,
        scope="consultation.progress",
        actor_id=actor.id,
        key=key,
        payload=payload,
        action=lambda: service.publish_progress(
            session,
            actor=actor,
            consultation_id=consultation_id,
            payload=payload,
            directory=directory,
        ),
    )


@router.post("/consultations/{consultation_id}/final-reply", summary="给出最终答复并办结")
def final_reply(
    consultation_id: int,
    payload: FinalReplyRequest,
    session: SessionDep,
    actor: CurrentUserDep,
    key: IdempotencyKey,
) -> JSONResponse:
    return write_json(
        session=session,
        scope="consultation.final_reply",
        actor_id=actor.id,
        key=key,
        payload=payload,
        action=lambda: service.final_reply(
            session, actor=actor, consultation_id=consultation_id, payload=payload
        ),
    )


@router.post("/consultations/{consultation_id}/withdraw-reply", summary="撤销最终答复")
def withdraw_reply(
    consultation_id: int,
    payload: WithdrawReplyRequest,
    session: SessionDep,
    actor: CurrentUserDep,
    directory: DirectoryDep,
    key: IdempotencyKey,
) -> JSONResponse:
    return write_json(
        session=session,
        scope="consultation.withdraw_reply",
        actor_id=actor.id,
        key=key,
        payload=payload,
        action=lambda: service.withdraw_reply(
            session,
            actor=actor,
            consultation_id=consultation_id,
            payload=payload,
            directory=directory,
        ),
    )


@router.post("/consultations/{consultation_id}/contact-records", summary="登记联系记录")
def add_contact_record(
    consultation_id: int,
    payload: ContactRecordRequest,
    session: SessionDep,
    actor: CurrentUserDep,
    key: IdempotencyKey,
) -> JSONResponse:
    return write_json(
        session=session,
        scope="consultation.contact_record",
        actor_id=actor.id,
        key=key,
        payload=payload,
        action=lambda: service.add_contact_record(
            session, actor=actor, consultation_id=consultation_id, payload=payload
        ),
        status_code=201,
    )


@router.get("/consultations/{consultation_id}/phone", summary="读取预留电话")
def handler_phone(
    consultation_id: int, session: SessionDep, actor: CurrentUserDep
) -> dict:
    return service.handler_phone(session, actor=actor, consultation_id=consultation_id)


@router.post("/consultations/{consultation_id}/close", summary="关闭咨询")
def close_consultation(
    consultation_id: int,
    payload: CloseRequest,
    session: SessionDep,
    actor: CurrentUserDep,
    key: IdempotencyKey,
) -> JSONResponse:
    return write_json(
        session=session,
        scope="consultation.close",
        actor_id=actor.id,
        key=key,
        payload=payload,
        action=lambda: service.close_consultation(
            session, actor=actor, consultation_id=consultation_id, payload=payload
        ),
    )
