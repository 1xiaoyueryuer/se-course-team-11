"""通知与督办服务应用入口。

除统一契约与 ``/healthz`` 外：消息中心 API、超时扫描与自动督办 worker、consultation outbox
消费 worker。后台循环只在 ``NOTIFICATION_WORKER_ENABLED`` 为真时启动，不阻塞业务请求。
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import func, select

from notification_service.config import get_settings
from notification_service.db import get_database
from notification_service.deps import close_upstream_clients
from notification_service.models import DispatchTask
from notification_service.router_internal import router as internal_router
from notification_service.router_messages import router as messages_router
from notification_service.worker import BackgroundWorker
from se_course_common.web import create_service_app

SERVICE_NAME = "notification"
VERSION = "0.2.0"
_TASK_STATUSES = ("pending", "done", "failed")


def _notification_metrics(metrics) -> None:
    try:
        with get_database().session_scope() as session:
            rows = session.execute(
                select(DispatchTask.status, func.count()).group_by(DispatchTask.status)
            ).all()
            counts = {status: count for status, count in rows}
        for status in _TASK_STATUSES:
            metrics.set_gauge(
                "se_course_dispatch_tasks",
                labels={"status": status},
                value=float(counts.get(status, 0)),
            )
    except Exception:  # noqa: BLE001 - 指标采集失败不影响业务
        return


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    worker = BackgroundWorker() if settings.worker_enabled else None
    app.state.worker = worker
    if worker is not None:
        worker.start()
    try:
        yield
    finally:
        if worker is not None:
            worker.stop()
        close_upstream_clients()
        get_database().dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    app = create_service_app(
        service_name=SERVICE_NAME,
        title="通知与督办服务",
        version=VERSION,
        cors_origins=settings.cors_origin_list,
        log_level=settings.log_level,
        lifespan=lifespan,
        health_checks=[("database", get_database().check)],
        database=get_database(),
        metric_collectors=[_notification_metrics],
    )
    app.include_router(messages_router)
    app.include_router(internal_router)
    return app


app = create_app()
