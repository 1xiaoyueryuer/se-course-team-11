import logging

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text

from identity_service.api import internal
from identity_service.api.router import api_router
from identity_service.config import get_settings
from identity_service.db import engine
from se_course_common.web import create_service_app

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    settings = get_settings()
    app = create_service_app(
        title="校园事务咨询 · 账号与单位服务",
        cors_origins=settings.cors_origins_list,
    )
    app.include_router(api_router, prefix="/api/v1")
    app.include_router(internal.router)

    @app.get("/healthz", include_in_schema=False)
    def healthz() -> JSONResponse:
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except Exception:
            logger.exception("identity health check failed")
            return JSONResponse(
                status_code=503, content={"service": "identity", "status": "unavailable"}
            )
        return JSONResponse(content={"service": "identity", "status": "ok", "database": "ok"})

    return app


app = create_app()
