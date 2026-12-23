"""内部接口：供 AI 索引读取已办结公开咨询的公开版本事实。

只允许持 ``X-Internal-Token`` 的服务调用，网关不代理 ``/internal/*``；返回体不含电话、
学号与内部记录，未办结或非公开返回 404。
"""

from fastapi import APIRouter

from consultation_service import service
from consultation_service.deps import InternalDep, SessionDep

router = APIRouter(prefix="/internal/consultations", tags=["internal"])


@router.get("/{consultation_id}/public-projection", summary="公开投影（内部）")
def public_projection(
    consultation_id: int, session: SessionDep, _: InternalDep
) -> dict:
    return service.public_projection(session, consultation_id)
