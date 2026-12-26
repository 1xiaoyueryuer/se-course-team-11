"""咨询办理服务应用入口。

M1 提供统一契约（错误信封、``request_id``、CORS）与 ``/healthz``；F03 加入学生提交、图片、
我的咨询与公开大厅；F04 加入单位办理、整改评价、常见问题标记与隐私申请。

路由按调用方分组：``router_student``／``router_unit``／``router_admin``／``router_public``／
``router_privacy``／``router_images`` 经网关的 ``/api/v1`` 前缀，``router_internal`` 只对内网开放。
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import func, select

from consultation_service.config import get_settings
from consultation_service.db import get_database
from consultation_service.deps import close_upstream_clients
from consultation_service.models import Consultation, OutboxEvent, Supervision
from consultation_service.router_admin import router as admin_router
from consultation_service.router_images import router as images_router
from consultation_service.router_internal import router as internal_router
from consultation_service.router_privacy import router as privacy_router
from consultation_service.router_public import router as public_router
from consultation_service.router_student import router as student_router
from consultation_service.router_unit import router as unit_router
from se_course_common.web import create_service_app

SERVICE_NAME = "consultation"
VERSION = "0.2.0"
_CONSULTATION_STATUSES = ("pending", "processing", "supervising", "closed", "cancelled")


def _consultation_metrics(metrics) -> None:
    try:
        with get_database().session_scope() as session:
            rows = session.execute(
                select(Consultation.status, func.count()).group_by(Consultation.status)
            ).all()
            counts = {status: count for status, count in rows}
            for status in _CONSULTATION_STATUSES:
                metrics.set_gauge(
                    "se_course_consultations",
                    labels={"status": status},
                    value=float(counts.get(status, 0)),
                )
            outbox = session.scalar(
                select(func.count())
                .select_from(OutboxEvent)
                .where(OutboxEvent.notification_consumed_at.is_(None))
            ) or 0
            open_supervisions = session.scalar(
                select(func.count())
                .select_from(Supervision)
                .where(Supervision.status == "open")
            ) or 0
        metrics.set_gauge("se_course_outbox_unconsumed", labels={}, value=float(outbox))
        metrics.set_gauge(
            "se_course_supervisions_open", labels={}, value=float(open_supervisions)
        )
    except Exception:  # noqa: BLE001 - 指标采集失败不影响业务
        return


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    close_upstream_clients()
    get_database().dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    app = create_service_app(
        service_name=SERVICE_NAME,
        title="咨询办理服务",
        version=VERSION,
        cors_origins=settings.cors_origin_list,
        log_level=settings.log_level,
        lifespan=lifespan,
        health_checks=[("database", get_database().check)],
        database=get_database(),
        metric_collectors=[_consultation_metrics],
    )
    app.include_router(student_router)
    app.include_router(unit_router)
    # images_router 含静态路径 /admin/consultations/images，必须先于
    # admin_router 的 /admin/consultations/{consultation_id} 挂载，避免被当作详情参数。
    app.include_router(images_router)
    app.include_router(admin_router)
    app.include_router(public_router)
    app.include_router(privacy_router)
    app.include_router(internal_router)
    return app


app = create_app()
