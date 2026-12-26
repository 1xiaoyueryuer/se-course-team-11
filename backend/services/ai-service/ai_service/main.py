"""智能问答服务应用入口。

M1 提供统一契约（错误信封、``request_id``、CORS）与 ``/healthz``；
F06 业务路由：聊天、会话、反馈、来源浏览、内部索引入口。
启动时从 DB 装载检索索引（BM25＋向量）到进程内存。
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from ai_service.config import get_settings
from ai_service.db import get_database
from ai_service.deps import get_model_relay
from ai_service.retrieval import registry
from ai_service.router_chat import router as chat_router
from ai_service.router_conversations import router as conversations_router
from ai_service.router_internal import router as internal_router
from se_course_common.web import create_service_app

SERVICE_NAME = "ai"
VERSION = "0.2.0"


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 启动：装载检索索引
    db = get_database()
    try:
        with db.session_scope() as session:
            registry.load(session)
    except Exception:
        # 数据库不可用时跳过（healthz 会在之后报告失败）
        import logging
        logging.getLogger(__name__).warning("检索索引启动装载失败（数据库可能未就绪）", exc_info=True)

    yield

    # 关闭
    relay = get_model_relay()
    await relay.aclose()
    db.dispose()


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
        database=get_database(),
    )
    app.include_router(chat_router)
    app.include_router(conversations_router)
    app.include_router(internal_router)
    return app


app = create_app()
