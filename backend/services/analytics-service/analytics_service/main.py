"""学校管理员统计报表。"""

from contextlib import asynccontextmanager
from datetime import date
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query

from analytics_service.config import get_settings
from analytics_service.db import get_database
from analytics_service.projection import refresh_projection
from analytics_service.report import build_report
from se_course_common.errors import AppError, ErrorCode
from se_course_common.internal import InternalClient
from se_course_common.security import CurrentUser, require_roles
from se_course_common.web import create_service_app

SERVICE_NAME = "analytics"
VERSION = "0.2.0"


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.identity = InternalClient(
        base_url=settings.identity_base_url,
        internal_token=settings.internal_token,
        service_label="身份服务",
    )
    app.state.consultation = InternalClient(
        base_url=settings.consultation_base_url,
        internal_token=settings.internal_token,
        service_label="咨询服务",
    )
    try:
        yield
    finally:
        app.state.identity.close()
        app.state.consultation.close()
        get_database().dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    app = create_service_app(
        service_name=SERVICE_NAME,
        title="统计服务（只读投影）",
        version=VERSION,
        cors_origins=settings.cors_origin_list,
        log_level=settings.log_level,
        lifespan=lifespan,
        health_checks=[("database", get_database().check)],
        database=get_database(),
    )
    admin = require_roles("admin", secret_getter=lambda: settings.jwt_secret)

    @app.get("/api/v1/analytics/report", summary="全校咨询统计（北京时间，含首尾日）")
    def report(
        current: Annotated[CurrentUser, Depends(admin)],
        start: Annotated[date, Query(alias="from")],
        end: Annotated[date, Query(alias="to")],
    ) -> dict:
        if start > end:
            raise HTTPException(400, "开始日期不能晚于结束日期")
        actor = app.state.identity.request(
            "GET", f"/internal/users/{current.id}/projection", expected_status=(200, 404)
        )
        if (
            not isinstance(actor, dict)
            or actor.get("user_id") != current.id
            or actor.get("role") != "admin"
            or actor.get("is_active") is not True
        ):
            raise AppError(ErrorCode.FORBIDDEN, "账号已被停用或不再具备管理员权限")
        with get_database().session_scope() as session:
            refresh_projection(session, app.state.consultation)
            return build_report(session, start, end)

    return app


app = create_app()
