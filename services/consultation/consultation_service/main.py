import logging

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text

from consultation_service.api.router import api_router
from consultation_service.config import get_settings
from consultation_service.db import engine
from se_course_common.web import create_service_app

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    settings = get_settings()
    app = create_service_app(
        title="校园事务咨询 · 咨询工单服务",
        cors_origins=settings.cors_origins_list,
    )
    app.include_router(api_router, prefix="/api/v1")

    @app.get("/healthz", include_in_schema=False)
    def healthz() -> JSONResponse:
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except Exception:
            logger.exception("consultation health check failed")
            return JSONResponse(
                status_code=503, content={"service": "consultation", "status": "unavailable"}
            )
        return JSONResponse(
            content={"service": "consultation", "status": "ok", "database": "ok"}
        )

    return app


app = create_app()
