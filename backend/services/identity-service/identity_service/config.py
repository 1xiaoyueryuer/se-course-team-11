"""身份与权限服务设置。"""

from functools import lru_cache

from pydantic import Field

from se_course_common.settings import CommonSettings


class Settings(CommonSettings):
    database_url: str = Field(
        validation_alias="IDENTITY_DATABASE_URL",
        description="本服务专用数据库账号连接串（只能访问 identity schema）",
    )
    refresh_ttl_days: int = Field(
        default=7,
        ge=1,
        le=30,
        validation_alias="IDENTITY_REFRESH_TTL_DAYS",
        description="刷新令牌有效期（天）",
    )
    login_max_failures: int = Field(
        default=5,
        ge=1,
        le=100,
        validation_alias="IDENTITY_LOGIN_MAX_FAILURES",
        description="窗口内连续登录失败达到该次数后临时锁定",
    )
    login_failure_window_seconds: int = Field(
        default=900,
        ge=1,
        validation_alias="IDENTITY_LOGIN_FAILURE_WINDOW_SECONDS",
        description="登录失败计数窗口（秒）",
    )
    login_lock_seconds: int = Field(
        default=900,
        ge=1,
        validation_alias="IDENTITY_LOGIN_LOCK_SECONDS",
        description="达到失败阈值后的临时锁定时长（秒）",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
