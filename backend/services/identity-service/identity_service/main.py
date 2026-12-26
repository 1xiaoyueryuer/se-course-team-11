"""身份与权限服务应用入口。

对外路由挂在 ``/api/v1`` 下（经网关访问），内部投影挂在 ``/internal`` 下且不经网关暴露。
"""

from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI
from sqlalchemy import func, select

from identity_service.config import get_settings
from identity_service.db import get_database
from identity_service.models import LoginGuard
from identity_service.router_admin import router as admin_router
from identity_service.router_auth import router as auth_router
from identity_service.router_internal import router as internal_router
from se_course_common.web import create_service_app

SERVICE_NAME = "identity"
VERSION = "0.2.0"


def _login_lockout_metrics(metrics) -> None:
    try:
        with get_database().session_scope() as session:
            active = session.scalar(
                select(func.count())
                .select_from(LoginGuard)
                .where(LoginGuard.locked_until > datetime.now(timezone.utc))
            ) or 0
        metrics.set_gauge("se_course_login_lockouts_active", labels={}, value=float(active))
    except Exception:  # noqa: BLE001 - 指标采集失败不影响业务
        return


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    get_database().dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    app = create_service_app(
        service_name=SERVICE_NAME,
        title="身份与权限服务",
        version=VERSION,
        cors_origins=settings.cors_origin_list,
        log_level=settings.log_level,
        lifespan=lifespan,
        health_checks=[("database", get_database().check)],
        database=get_database(),
        metric_collectors=[_login_lockout_metrics],
    )
    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(admin_router, prefix="/api/v1")
    app.include_router(internal_router)
    return app


app = create_app()
