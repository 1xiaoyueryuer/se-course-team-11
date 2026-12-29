"""学校管理员维护账号：预置、编辑、启停用、重置口令与审计查询。

所有写操作都要求原因（至少 4 个字符）并写审计；接受 ``Idempotency-Key``，重复提交返回
首次结果（见 ``se_course_common.idempotency.run_idempotent_write``）。管理员账号不开放注册，
本组接口是唯一的账号创建入口。
"""

import hashlib
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import JSONResponse

from identity_service import service
from identity_service.db import SCHEMA
from identity_service.deps import AdminActorDep, SessionDep
from identity_service.schemas import (
    AdminUserDetailOut,
    AdminUserOut,
    PasswordResetRequest,
    ReasonRequest,
    UserAuditOut,
    UserCreateRequest,
    UserUpdateRequest,
)
from se_course_common.idempotency import idempotency_key_dependency, run_idempotent_write
from se_course_common.pagination import Page, PageParams, page_params

router = APIRouter(prefix="/admin/users", tags=["admin-users"])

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


@router.get("", response_model=Page[AdminUserOut], summary="账号列表（分页）")
def list_users(
    session: SessionDep,
    actor: AdminActorDep,
    params: PageQuery,
    role: Annotated[str | None, Query(pattern=r"^(student|staff|admin)$")] = None,
    is_active: bool | None = None,
    q: Annotated[str | None, Query(max_length=64, description="按用户名／显示名／学号工号模糊查")] = None,
) -> dict:
    """按 ID 稳定排序；列表只返回遮挡电话，完整电话在账号详情接口。"""

    return service.list_users(
        session, params=params, role=role, is_active=is_active, keyword=q
    )


@router.post("", response_model=AdminUserDetailOut, status_code=status.HTTP_201_CREATED,
             summary="预置账号")
def create_user(
    payload: UserCreateRequest,
    session: SessionDep,
    actor: AdminActorDep,
    idempotency_key: IdempotencyKey = None,
) -> JSONResponse:
    def action() -> dict:
        user = service.create_user(session, actor_id=actor.id, payload=payload)
        return service.admin_detail_view(user).model_dump(mode="json")

    return _write(
        scope="identity.admin.create_user",
        actor_id=actor.id,
        key=idempotency_key,
        payload=payload.model_dump(mode="json"),
        action=action,
        status_code=status.HTTP_201_CREATED,
        session=session,
    )


@router.get("/{user_id}", response_model=AdminUserDetailOut, summary="账号详情")
def get_user(user_id: int, session: SessionDep, actor: AdminActorDep) -> AdminUserDetailOut:
    """按权限矩阵返回完整预留电话；不返回口令摘要。"""

    return service.admin_detail_view(service.get_user(session, user_id=user_id))


@router.patch("/{user_id}", response_model=AdminUserDetailOut, summary="编辑账号")
def update_user(
    user_id: int,
    payload: UserUpdateRequest,
    session: SessionDep,
    actor: AdminActorDep,
    idempotency_key: IdempotencyKey = None,
) -> JSONResponse:
    def action() -> dict:
        user = service.update_user(
            session, actor_id=actor.id, user_id=user_id, payload=payload
        )
        return service.admin_detail_view(user).model_dump(mode="json")

    return _write(
        scope="identity.admin.update_user",
        actor_id=actor.id,
        key=idempotency_key,
        payload={"user_id": user_id, **payload.model_dump(mode="json")},
        action=action,
        status_code=status.HTTP_200_OK,
        session=session,
    )


@router.post("/{user_id}/enable", response_model=AdminUserDetailOut, summary="启用账号")
def enable_user(
    user_id: int,
    payload: ReasonRequest,
    session: SessionDep,
    actor: AdminActorDep,
    idempotency_key: IdempotencyKey = None,
) -> JSONResponse:
    def action() -> dict:
        user = service.set_active(
            session,
            actor_id=actor.id,
            user_id=user_id,
            active=True,
            reason=payload.reason,
        )
        return service.admin_detail_view(user).model_dump(mode="json")

    return _write(
        scope="identity.admin.enable_user",
        actor_id=actor.id,
        key=idempotency_key,
        payload={"user_id": user_id, "reason": payload.reason},
        action=action,
        status_code=status.HTTP_200_OK,
        session=session,
    )


@router.post("/{user_id}/disable", response_model=AdminUserDetailOut, summary="停用账号")
def disable_user(
    user_id: int,
    payload: ReasonRequest,
    session: SessionDep,
    actor: AdminActorDep,
    idempotency_key: IdempotencyKey = None,
) -> JSONResponse:
    def action() -> dict:
        user = service.set_active(
            session,
            actor_id=actor.id,
            user_id=user_id,
            active=False,
            reason=payload.reason,
        )
        return service.admin_detail_view(user).model_dump(mode="json")

    return _write(
        scope="identity.admin.disable_user",
        actor_id=actor.id,
        key=idempotency_key,
        payload={"user_id": user_id, "reason": payload.reason},
        action=action,
        status_code=status.HTTP_200_OK,
        session=session,
    )


@router.post("/{user_id}/reset-password", response_model=AdminUserDetailOut,
             summary="重置口令")
def reset_password(
    user_id: int,
    payload: PasswordResetRequest,
    session: SessionDep,
    actor: AdminActorDep,
    idempotency_key: IdempotencyKey = None,
) -> JSONResponse:
    def action() -> dict:
        user = service.reset_password(
            session,
            actor_id=actor.id,
            user_id=user_id,
            password=payload.password,
            reason=payload.reason,
        )
        return service.admin_detail_view(user).model_dump(mode="json")

    return _write(
        scope="identity.admin.reset_password",
        actor_id=actor.id,
        key=idempotency_key,
        # 指纹需包含新口令，但幂等记录只保存单向摘要，不保存明文口令。
        payload={
            "user_id": user_id,
            "reason": payload.reason,
            "password_digest": hashlib.sha256(payload.password.encode("utf-8")).hexdigest(),
        },
        action=action,
        status_code=status.HTTP_200_OK,
        session=session,
    )


@router.get("/{user_id}/audits", response_model=Page[UserAuditOut], summary="账号审计记录")
def list_audits(
    user_id: int, session: SessionDep, actor: AdminActorDep, params: PageQuery
) -> dict:
    """按时间倒序返回该账号的管理操作审计（前后值只含安全字段）。"""

    return service.list_audits(session, user_id=user_id, params=params)
