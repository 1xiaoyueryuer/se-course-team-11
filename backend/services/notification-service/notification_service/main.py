"""通知与督办服务应用入口。

M1 只提供统一契约（错误信封、``request_id``、CORS）与 ``/healthz``；
F0x 的业务路由按功能方案在本服务内加入。
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from notification_service.config import get_settings
from notification_service.db import get_database
from se_course_common.web import create_service_app

SERVICE_NAME = "notification"
VERSION = "0.1.0"


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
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
    )
    return app


app = create_app()
