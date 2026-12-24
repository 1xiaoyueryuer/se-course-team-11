"""智能问答服务设置。"""

from functools import lru_cache

from pydantic import Field

from se_course_common.settings import CommonSettings


class Settings(CommonSettings):
    database_url: str = Field(
        validation_alias="AI_DATABASE_URL",
        description="本服务专用数据库账号连接串（只能访问 ai schema）",
    )
    consultation_base_url: str = Field(
        default="http://127.0.0.1:8003",
        validation_alias="CONSULTATION_BASE_URL",
        description="咨询办理服务地址（读取已办结公开投影，内部令牌调用）",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
