"""内部接口：显式执行一个通知 worker 周期（本地验证／运维排障）。

后台线程与这个接口调用同一 ``worker.run_cycle``；内部令牌保护，网关不代理。
"""

from datetime import datetime

from fastapi import APIRouter, Query

from notification_service import worker
from notification_service.deps import (
    AIDep,
    ConsultationDep,
    IdentityDep,
    InternalDep,
    SessionDep,
)

router = APIRouter(prefix="/internal", tags=["internal"])


@router.post("/workers/run", summary="执行一个通知 worker 周期（内部）")
def run_worker(
    session: SessionDep,
    _: InternalDep,
    consultation: ConsultationDep,
    identity: IdentityDep,
    ai: AIDep,
    at: datetime | None = Query(
        default=None, description="冻结本轮扫描／重试时刻（RFC3339）；缺省当前时刻"
    ),
) -> dict:
    return worker.run_cycle(
        session, consultation=consultation, identity=identity, at=at, ai=ai
    )
