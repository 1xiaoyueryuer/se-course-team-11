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


@lru_cache
def get_settings() -> Settings:
    return Settings()
