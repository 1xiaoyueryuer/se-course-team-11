from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """All backend configuration comes from environment variables or backend/.env."""

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    database_url: str = "postgresql+psycopg://postgres:postgres@127.0.0.1:5432/se_course"
    # Development-only placeholder. Real deployments must set JWT_SECRET in .env.
    jwt_secret: str = Field(default="dev-only-change-me-secret-at-least-32-chars", min_length=32)
    jwt_ttl_minutes: int = Field(default=720, gt=0)
    bcrypt_rounds: int = Field(default=12, ge=4, le=31)
    upload_dir: str = "../var/uploads"
    max_image_mb: int = Field(default=5, gt=0)
    max_images_per_ticket: int = Field(default=3, ge=0)
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    @property
    def cors_origins_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
