"""服务公共设置。

共享字段（令牌密钥、内部令牌、CORS、日志级别）来自固定环境变量；
数据库连接与上游地址由各服务在 ``config.py`` 中用带前缀的变量声明，
避免把某一服务的连接串写进公共包。
"""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_CORS_ORIGINS = (
    "http://localhost:5173,http://127.0.0.1:5173,"
    "http://localhost:5174,http://127.0.0.1:5174,"
    "http://localhost:5175,http://127.0.0.1:5175,"
    "http://localhost:5176,http://127.0.0.1:5176"
)


class CommonSettings(BaseSettings):
    model_config = SettingsConfigDict(
        extra="ignore",
        case_sensitive=False,
        env_file=".env",
        env_file_encoding="utf-8",
    )

    jwt_secret: str = Field(min_length=32, description="HS256 签名密钥，至少 32 字符")
    jwt_ttl_minutes: int = Field(default=30, ge=1, le=1440)
    internal_token: str = Field(min_length=8, description="服务间调用共享令牌")
    cors_origins: str = DEFAULT_CORS_ORIGINS
    log_level: str = "INFO"

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]
