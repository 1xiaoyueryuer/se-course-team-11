"""内部接口：供其他服务读取最小用户投影。

只允许持 ``X-Internal-Token`` 的服务调用，且不经网关暴露（网关对 ``/internal/*`` 返回 404）。
投影不含口令摘要与完整电话，只给 ``has_phone``。
"""

from fastapi import APIRouter

from identity_service import service
from identity_service.deps import InternalDep, SessionDep
from identity_service.schemas import ProjectionOut

router = APIRouter(prefix="/internal/users", tags=["internal"])


@router.get("/{user_id}/projection", response_model=ProjectionOut, summary="最小用户投影")
def user_projection(user_id: int, session: SessionDep, _: InternalDep) -> ProjectionOut:
    return service.projection(session, user_id=user_id)
