"""基础数据与目录服务应用入口。

M1 提供统一契约（错误信封、``request_id``、CORS）与 ``/healthz``；F02 在本服务内加入
单位、主题、关联、工作日历与答复时限设置（对外 ``/api/v1``，内部 ``/internal``）。
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from directory_service.config import get_settings
from directory_service.db import get_database
from directory_service.deps import close_identity_client
from directory_service.router_admin import router as admin_router
from directory_service.router_directory import router as directory_router
from directory_service.router_internal import router as internal_router
from se_course_common.web import create_service_app

SERVICE_NAME = "directory"
VERSION = "0.2.0"


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    close_identity_client()
    get_database().dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    app = create_service_app(
        service_name=SERVICE_NAME,
        title="基础数据与目录服务",
        version=VERSION,
        cors_origins=settings.cors_origin_list,
        log_level=settings.log_level,
        lifespan=lifespan,
        health_checks=[("database", get_database().check)],
        database=get_database(),
    )
    app.include_router(directory_router)
    app.include_router(admin_router)
    app.include_router(internal_router)
    return app


app = create_app()
