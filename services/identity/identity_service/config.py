from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

SERVICE_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    """Configuration for the identity service (environment variables or identity/.env)."""

    model_config = SettingsConfigDict(
        env_file=SERVICE_DIR / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    identity_database_url: str = (
        "postgresql+psycopg://postgres:postgres@127.0.0.1:5432/se_course_identity"
    )
    # Development-only placeholders. Real deployments must set JWT_SECRET and INTERNAL_TOKEN.
    jwt_secret: str = Field(default="dev-only-change-me-secret-at-least-32-chars", min_length=32)
    jwt_ttl_minutes: int = Field(default=720, gt=0)
    bcrypt_rounds: int = Field(default=12, ge=4, le=31)
    internal_token: str = Field(default="dev-only-internal-token-change-me", min_length=16)
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    @property
    def cors_origins_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
