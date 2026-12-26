"""隐私与可见范围申请：学生本人或目标单位提出，学校管理员审批后执行。

申请列表支持按咨询过滤并返回申请人姓名投影；申请人可撤回待审批申请。批准打码在同一事务内
替换公开版本正文，并同步更新公开阶段进展与最终答复，发布 ``consultation.publication.changed.v1``；
审批结果通过 ``consultation.privacy_decided.v1`` 通知申请人。批准转受限则把咨询移出公开厅。
"""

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
)
from consultation_service.schemas import (
    PrivacyDecisionRequest,
    PrivacyRequestCreate,
    PrivacyWithdrawRequest,
    SensitivePublicTextRequest,
    SensitiveReasonRequest,
    SensitiveRedactRequest,
)
from consultation_service.write import write_json
from se_course_common.idempotency import idempotency_key_dependency

router = APIRouter(prefix="/api/v1", tags=["consultation-privacy"])

IdempotencyKey = Annotated[str | None, Depends(idempotency_key_dependency)]


@router.post("/privacy-requests", status_code=201, summary="提交打码或可见范围申请")
def create_privacy_request(
    payload: PrivacyRequestCreate,
    session: SessionDep,
    actor: CurrentUserDep,
    identity: IdentityDep,
    key: IdempotencyKey,
) -> JSONResponse:
    return write_json(
        session=session,
        scope="privacy.create",
        actor_id=actor.id,
        key=key,
        payload=payload,
        action=lambda: service.create_privacy_request(
            session, actor=actor, payload=payload, identity=identity
        ),
        status_code=201,
    )


@router.get("/privacy-requests", summary="隐私申请列表")
def list_privacy_requests(
    session: SessionDep,
    actor: CurrentUserDep,
    identity: IdentityDep,
    params: PageQuery,
    status: Annotated[
        str | None, Query(description="pending／approved／rejected／withdrawn")
    ] = None,
    consultation_id: Annotated[
        int | None, Query(gt=0, description="按关联咨询 ID 过滤")
    ] = None,
) -> dict:
    return service.list_privacy_requests(
        session,
        actor=actor,
        params=params,
        status=status,
        consultation_id=consultation_id,
        identity=identity,
    )


@router.post("/privacy-requests/{request_id}/withdraw", summary="申请人撤回待审批隐私申请")
def withdraw_privacy_request(
    request_id: int,
    payload: PrivacyWithdrawRequest,
    session: SessionDep,
    actor: CurrentUserDep,
    identity: IdentityDep,
    key: IdempotencyKey,
) -> JSONResponse:
    return write_json(
        session=session,
        scope="privacy.withdraw",
        actor_id=actor.id,
        key=key,
        payload=payload,
        action=lambda: service.withdraw_privacy_request(
            session, actor=actor, request_id=request_id, identity=identity
        ),
    )


@router.patch("/privacy-requests/{request_id}", summary="审批隐私申请")
def decide_privacy_request(
    request_id: int,
    payload: PrivacyDecisionRequest,
    session: SessionDep,
    actor: AdminActorDep,
    identity: IdentityDep,
    key: IdempotencyKey,
) -> JSONResponse:
    return write_json(
        session=session,
        scope="privacy.decide",
        actor_id=actor.id,
        key=key,
        payload=payload,
        action=lambda: service.decide_privacy_request(
            session, actor=actor, request_id=request_id, payload=payload, identity=identity
        ),
    )


@router.get(
    "/admin/privacy-requests/{request_id}/redaction-preview",
    summary="管理员批准打码前预览公开正文／阶段进展／最终答复",
)
def privacy_redaction_preview(
    request_id: int,
    session: SessionDep,
    actor: AdminActorDep,
) -> dict:
    return service.privacy_redaction_preview(session, actor=actor, request_id=request_id)


@router.get("/admin/sensitive-findings", summary="敏感信息提示列表（仅管理员）")
def list_sensitive_findings(
    session: SessionDep,
    actor: AdminActorDep,
    params: PageQuery,
    status: Annotated[
        str | None, Query(description="pending／resolved／ignored／superseded")
    ] = None,
) -> dict:
    return service.list_sensitive_findings(
        session, actor=actor, params=params, status=status
    )


@router.post(
    "/admin/sensitive-findings/{finding_id}/redact",
    summary="管理员确认打码并替换公开版本",
)
def redact_sensitive_finding(
    finding_id: int,
    payload: SensitiveRedactRequest,
    session: SessionDep,
    actor: AdminActorDep,
    key: IdempotencyKey,
) -> JSONResponse:
    return write_json(
        session=session,
        scope="sensitive.redact",
        actor_id=actor.id,
        key=key,
        payload=payload,
        action=lambda: service.redact_sensitive_finding(
            session, actor=actor, finding_id=finding_id, payload=payload
        ),
    )


@router.patch(
    "/admin/sensitive-findings/{finding_id}/public-text",
    summary="管理员再次修改当前公开文本",
)
def update_sensitive_finding_public_text(
    finding_id: int,
    payload: SensitivePublicTextRequest,
    session: SessionDep,
    actor: AdminActorDep,
    key: IdempotencyKey,
) -> JSONResponse:
    return write_json(
        session=session,
        scope="sensitive.public_text",
        actor_id=actor.id,
        key=key,
        payload=payload,
        action=lambda: service.update_sensitive_finding_public_text(
            session, actor=actor, finding_id=finding_id, payload=payload
        ),
    )


@router.post(
    "/admin/sensitive-findings/{finding_id}/restrict",
    summary="管理员确认转为受限可见",
)
def restrict_sensitive_finding(
    finding_id: int,
    payload: SensitiveReasonRequest,
    session: SessionDep,
    actor: AdminActorDep,
    key: IdempotencyKey,
) -> JSONResponse:
    return write_json(
        session=session,
        scope="sensitive.restrict",
        actor_id=actor.id,
        key=key,
        payload=payload,
        action=lambda: service.restrict_sensitive_finding(
            session, actor=actor, finding_id=finding_id, payload=payload
        ),
    )


@router.post(
    "/admin/sensitive-findings/{finding_id}/ignore",
    summary="管理员忽略敏感信息提示",
)
def ignore_sensitive_finding(
    finding_id: int,
    payload: SensitiveReasonRequest,
    session: SessionDep,
    actor: AdminActorDep,
    key: IdempotencyKey,
) -> JSONResponse:
    return write_json(
        session=session,
        scope="sensitive.ignore",
        actor_id=actor.id,
        key=key,
        payload=payload,
        action=lambda: service.ignore_sensitive_finding(
            session, actor=actor, finding_id=finding_id, payload=payload
        ),
    )
