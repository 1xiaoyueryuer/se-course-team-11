"""网关设置与域名路由表。

网关不连数据库、不持有业务数据；它只做路径路由、`request_id` 透传、请求体大小限制与
健康聚合。``/internal/*`` 前缀永不对外代理。
"""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from se_course_common.settings import DEFAULT_CORS_ORIGINS

# 域名 -> 上游；键与服务名一致，便于健康检查与日志。
UPSTREAM_NAMES = (
    "identity",
    "directory",
    "consultation",
    "notification",
    "analytics",
    "ai",
)

# 路径前缀 -> 域名。归属以需求规格 §7 与各功能方案的接口路径为准；
# 匹配按前缀长度从长到短，避免 /api/v1/me/consultations 被 /api/v1/me 抢走。
DOMAIN_PREFIXES: dict[str, tuple[str, ...]] = {
    "identity": (
        "/api/v1/auth",
        "/api/v1/users",
        "/api/v1/profile",
        "/api/v1/admin/users",
    ),
    "directory": (
        "/api/v1/units",
        "/api/v1/topics",
        "/api/v1/topic-units",
        "/api/v1/calendar",
        "/api/v1/deadline-settings",
        "/api/v1/directory-audits",
    ),
    "consultation": (
        "/api/v1/consultations",
        "/api/v1/me/consultations",
        "/api/v1/public/consultations",
        "/api/v1/unit/consultations",
        "/api/v1/admin/consultations",
        "/api/v1/admin/sensitive-findings",
        "/api/v1/admin/privacy-requests",
        "/api/v1/images",
        "/api/v1/faq",
        "/api/v1/privacy-requests",
        "/api/v1/marking-requests",
    ),
    "notification": ("/api/v1/notifications", "/api/v1/messages"),
    "analytics": ("/api/v1/analytics", "/api/v1/statistics"),
    "ai": ("/api/v1/ai",),
}

# 逐跳首部不应转发。
HOP_BY_HOP_HEADERS = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailer",
        "transfer-encoding",
        "upgrade",
    }
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        extra="ignore", case_sensitive=False, env_file=".env", env_file_encoding="utf-8"
    )

    identity_base_url: str = Field(default="http://127.0.0.1:8001", validation_alias="IDENTITY_BASE_URL")
    directory_base_url: str = Field(default="http://127.0.0.1:8002", validation_alias="DIRECTORY_BASE_URL")
    consultation_base_url: str = Field(
        default="http://127.0.0.1:8003", validation_alias="CONSULTATION_BASE_URL"
    )
    notification_base_url: str = Field(
        default="http://127.0.0.1:8004", validation_alias="NOTIFICATION_BASE_URL"
    )
    analytics_base_url: str = Field(default="http://127.0.0.1:8005", validation_alias="ANALYTICS_BASE_URL")
    ai_base_url: str = Field(default="http://127.0.0.1:8006", validation_alias="AI_BASE_URL")
    upstream_timeout_seconds: float = Field(default=90.0, validation_alias="UPSTREAM_TIMEOUT_SECONDS")
    health_timeout_seconds: float = Field(default=3.0, validation_alias="HEALTH_TIMEOUT_SECONDS")
    max_request_mb: int = Field(default=20, ge=1, le=200, validation_alias="MAX_REQUEST_MB")
    cors_origins: str = DEFAULT_CORS_ORIGINS
    log_level: str = "INFO"

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def upstreams(self) -> dict[str, str]:
        return {
            "identity": self.identity_base_url,
            "directory": self.directory_base_url,
            "consultation": self.consultation_base_url,
            "notification": self.notification_base_url,
            "analytics": self.analytics_base_url,
            "ai": self.ai_base_url,
        }

        }

    @property
    def max_request_bytes(self) -> int:
        return self.max_request_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()


def resolve_domain(path: str) -> str | None:
    """把 ``/api/v1/...`` 路径映射到域名；未登记返回 ``None``。"""

    best: tuple[int, str] | None = None
    for domain, prefixes in DOMAIN_PREFIXES.items():
        for prefix in prefixes:
            if path == prefix or path.startswith(prefix + "/"):
                if best is None or len(prefix) > best[0]:
                    best = (len(prefix), domain)
    return best[1] if best else None
