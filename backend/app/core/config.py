"""Application settings, loaded from environment variables / backend/.env."""

from __future__ import annotations

import secrets
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"), env_file_encoding="utf-8", extra="ignore"
    )

    # Security
    jwt_secret: str = ""
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 720

    # Database
    mongodb_uri: str = ""
    mongodb_db: str = "mediscan_ai"

    # Gemini
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"
    gemini_timeout_seconds: int = 30

    # OCR
    ocr_engine: str = "auto"  # auto | easyocr | tesseract
    tesseract_cmd: str = ""
    ocr_min_confidence: float = 0.35

    # Models / thresholds
    model_dir: str = str(PROJECT_ROOT / "ml_pipelines" / "artifacts")
    imaging_confidence_threshold: float = 0.70
    rf_confidence_threshold: float = 0.65

    # Uploads
    storage_dir: str = str(BACKEND_DIR / "storage")
    max_upload_mb: int = 50

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    @property
    def model_path(self) -> Path:
        p = Path(self.model_dir)
        return p if p.is_absolute() else (BACKEND_DIR / p).resolve()

    @property
    def storage_path(self) -> Path:
        p = Path(self.storage_dir)
        p = p if p.is_absolute() else (BACKEND_DIR / p).resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if not s.jwt_secret or s.jwt_secret.startswith("change-me"):
        # No real secret configured: make one once and keep it, so logins survive a restart.
        secret_file = s.storage_path / "jwt_secret.txt"
        if not secret_file.exists():
            secret_file.write_text(secrets.token_urlsafe(48))
        s.jwt_secret = secret_file.read_text()
    return s
