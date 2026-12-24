"""内部接口：AI 公开版本和统计用的最小字段投影。

只允许持 ``X-Internal-Token`` 的服务调用，网关不代理 ``/internal/*``；返回体不含电话、
学号与内部记录，AI 公开投影对未办结或非公开咨询返回 404。
"""

from fastapi import APIRouter

from consultation_service import service
from consultation_service.analytics import analytics_projection
from consultation_service.deps import InternalDep, PageQuery, SessionDep

router = APIRouter(prefix="/internal", tags=["internal"])


@router.get("/consultations/{consultation_id}/public-projection", summary="公开投影（内部）")
def public_projection(
    consultation_id: int, session: SessionDep, _: InternalDep
) -> dict:
    return service.public_projection(session, consultation_id)


@router.get("/analytics/projection", summary="统计投影（内部）")
def report_source(session: SessionDep, _: InternalDep, params: PageQuery) -> dict:
    return analytics_projection(session, params)
