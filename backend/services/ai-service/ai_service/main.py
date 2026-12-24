"""智能问答服务应用入口。

提供统一契约（错误信封、``request_id``、CORS）、``/healthz`` 与简易检索版问答接口；
真实模型、语料导入等 F06 能力后续在本服务内补充。
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from ai_service.config import get_settings
from ai_service.db import get_database
from ai_service.deps import close_consultation_client
from ai_service.router_chat import router as chat_router
from se_course_common.web import create_service_app

SERVICE_NAME = "ai"
VERSION = "0.2.0"


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    close_consultation_client()
    get_database().dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    app = create_service_app(
        service_name=SERVICE_NAME,
        title="智能问答服务",
        version=VERSION,
        cors_origins=settings.cors_origin_list,
        log_level=settings.log_level,
        lifespan=lifespan,
        health_checks=[("database", get_database().check)],
    )
    app.include_router(chat_router)
    return app


app = create_app()
