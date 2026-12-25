"""Application settings, loaded from environment variables / backend/.env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"), env_file_encoding="utf-8", extra="ignore"
    )

    vercel: bool = False   # Vercel sets VERCEL=1. Its disk is read-only, so everything goes to MongoDB there.

    # Security
    jwt_secret: str = ""   # empty: a random one is made once and kept with the data
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 720

    # Database
    mongodb_uri: str = ""
    mongodb_db: str = "mediscan_ai"

    # Gemini
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.1-flash-lite"   # quick, and rarely rate-limited on the free tier
    gemini_backup_model: str = "gemini-3.8-flash"   # used when the first one is busy or fails
    gemini_timeout_seconds: int = 15   # for each try

    # Models / thresholds
    model_dir: str = str(BACKEND_DIR / "models")
    ocr_min_confidence: float = 0.6
    imaging_confidence_threshold: float = 0.70
    rf_confidence_threshold: float = 0.65

    # Uploads
    storage_dir: str = str(BACKEND_DIR / "storage")
    max_upload_mb: int = 120   # the same limit as the website (api.js) and MAX_PARTS

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    @property
    def model_path(self) -> Path:
        return (BACKEND_DIR / self.model_dir).resolve()   # an absolute model_dir replaces BACKEND_DIR

    @property
    def storage_path(self) -> Path:
        path = (BACKEND_DIR / self.storage_dir).resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
