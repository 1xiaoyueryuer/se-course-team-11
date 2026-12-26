"""内部接口：供其他服务读取最小用户投影与（按需的）预留电话。

只允许持 ``X-Internal-Token`` 的服务调用，且不经网关暴露（网关对 ``/internal/*`` 返回 404）。
投影不含口令摘要与完整电话，只给 ``has_phone``；完整电话只通过 ``/phone`` 单独提供，
供咨询在“学生选择带入电话”时保存快照，读接口不复用该端点。
"""

from fastapi import APIRouter, Query

from identity_service import service
from identity_service.deps import InternalDep, SessionDep
from identity_service.schemas import PhoneOut, ProjectionListOut, ProjectionOut
from se_course_common.errors import AppError, ErrorCode
from se_course_common.internal import MAX_IDS_PER_CALL

router = APIRouter(prefix="/internal/users", tags=["internal"])


@router.get("/admins", response_model=ProjectionListOut, summary="启用管理员最小投影列表")
def active_admins(session: SessionDep, _: InternalDep) -> ProjectionListOut:
    return service.active_admins(session)


@router.get("/projections", response_model=ProjectionListOut, summary="按 ID 批量读取最小投影")
def user_projections(
    session: SessionDep,
    _: InternalDep,
    ids: str = Query(..., description="逗号分隔的用户 ID"),
) -> ProjectionListOut:
    parts = [part.strip() for part in ids.split(",") if part.strip()]
    try:
        user_ids = [int(part) for part in parts]
    except ValueError as exc:
        raise AppError(
            ErrorCode.VALIDATION_FAILED,
            "ids 须为逗号分隔的整数",
            field_errors={"ids": "格式不合法"},
        ) from exc
    if not user_ids:
        raise AppError(
            ErrorCode.VALIDATION_FAILED,
            "至少提供一个用户 ID",
            field_errors={"ids": "不能为空"},
        )
    if len(user_ids) > MAX_IDS_PER_CALL:
        raise AppError(
            ErrorCode.VALIDATION_FAILED,
            f"一次最多查询 {MAX_IDS_PER_CALL} 个用户",
            field_errors={"ids": f"不得超过 {MAX_IDS_PER_CALL} 个"},
        )
    return service.projections_by_ids(session, user_ids=user_ids)


@router.get("/{user_id}/projection", response_model=ProjectionOut, summary="最小用户投影")
def user_projection(user_id: int, session: SessionDep, _: InternalDep) -> ProjectionOut:
    return service.projection(session, user_id=user_id)


@router.get("/{user_id}/phone", response_model=PhoneOut, summary="预留电话（内部）")
def user_phone(user_id: int, session: SessionDep, _: InternalDep) -> PhoneOut:
    return service.phone_projection(session, user_id=user_id)
