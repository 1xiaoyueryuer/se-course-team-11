"""身份与权限服务应用入口。

对外路由挂在 ``/api/v1`` 下（经网关访问），内部投影挂在 ``/internal`` 下且不经网关暴露。
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from identity_service.config import get_settings
from identity_service.db import get_database
from identity_service.router_admin import router as admin_router
from identity_service.router_auth import router as auth_router
from identity_service.router_internal import router as internal_router
from se_course_common.web import create_service_app

SERVICE_NAME = "identity"
VERSION = "0.2.0"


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
    )
    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(admin_router, prefix="/api/v1")
    app.include_router(internal_router)
    return app


app = create_app()
