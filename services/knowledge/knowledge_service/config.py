from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

SERVICE_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Configuration for the knowledge service (environment variables or knowledge/.env)."""

    model_config = SettingsConfigDict(
        env_file=SERVICE_DIR / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    knowledge_database_url: str = (
        "postgresql+psycopg://postgres:postgres@127.0.0.1:5432/se_course_knowledge"
    )
    # Development-only placeholders. Real deployments must set JWT_SECRET and INTERNAL_TOKEN.
    jwt_secret: str = Field(default="dev-only-change-me-secret-at-least-32-chars", min_length=32)
    internal_token: str = Field(default="dev-only-internal-token-change-me", min_length=16)
    identity_base_url: str = "http://127.0.0.1:8001"
    identity_timeout_seconds: float = Field(default=5.0, gt=0)
    upload_dir: str = str(REPO_ROOT / "var" / "uploads" / "knowledge")
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    @property
    def cors_origins_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
