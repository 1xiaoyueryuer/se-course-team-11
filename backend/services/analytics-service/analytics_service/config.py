"""统计服务（只读投影）设置。"""

from functools import lru_cache

from pydantic import Field

from se_course_common.settings import CommonSettings


class Settings(CommonSettings):
    database_url: str = Field(
        validation_alias="ANALYTICS_DATABASE_URL",
        description="本服务专用数据库账号连接串（只能访问 analytics schema）",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
