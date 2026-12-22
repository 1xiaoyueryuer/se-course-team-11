"""基础数据与目录服务设置。"""

from functools import lru_cache

from pydantic import Field

from se_course_common.settings import CommonSettings


class Settings(CommonSettings):
    database_url: str = Field(
        validation_alias="DIRECTORY_DATABASE_URL",
        description="本服务专用数据库账号连接串（只能访问 directory schema）",
    )
    identity_base_url: str = Field(
        default="http://127.0.0.1:8001",
        validation_alias="IDENTITY_BASE_URL",
        description="身份服务地址，用于复核管理员账号状态",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
