"""通知与督办服务设置。"""

from functools import lru_cache

from pydantic import Field

from se_course_common.settings import CommonSettings


class Settings(CommonSettings):
    database_url: str = Field(
        validation_alias="NOTIFICATION_DATABASE_URL",
        description="本服务专用数据库账号连接串（只能访问 notification schema）",
    )
    consultation_base_url: str = Field(
        default="http://127.0.0.1:8003",
        validation_alias="CONSULTATION_BASE_URL",
        description="consultation 内部接口地址",
    )
    identity_base_url: str = Field(
        default="http://127.0.0.1:8001",
        validation_alias="IDENTITY_BASE_URL",
        description="identity 内部接口地址（读取启用管理员收件人）",
    )
    ai_base_url: str = Field(
        default="http://127.0.0.1:8006",
        validation_alias="AI_BASE_URL",
        description="ai 内部接口地址（同步公开版本变更到检索索引）",
    )
    worker_enabled: bool = Field(
        default=True,
        validation_alias="NOTIFICATION_WORKER_ENABLED",
        description="是否在服务生命周期内启动轮询 worker",
    )
    worker_interval_seconds: float = Field(
        default=30.0,
        ge=1.0,
        validation_alias="NOTIFICATION_WORKER_INTERVAL_SECONDS",
        description="后台 worker 扫描间隔（秒）",
    )
    worker_batch_size: int = Field(
        default=100,
        ge=1,
        le=500,
        validation_alias="NOTIFICATION_WORKER_BATCH_SIZE",
    )
    worker_max_attempts: int = Field(
        default=5,
        ge=1,
        le=20,
        validation_alias="NOTIFICATION_WORKER_MAX_ATTEMPTS",
    )
    worker_base_backoff_seconds: int = Field(
        default=30,
        ge=1,
        le=3600,
        validation_alias="NOTIFICATION_WORKER_BASE_BACKOFF_SECONDS",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
