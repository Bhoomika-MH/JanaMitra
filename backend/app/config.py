"""Application configuration loaded safely from environment variables."""
from __future__ import annotations

import logging
import os
import secrets
from pathlib import Path

_logger = logging.getLogger("civicsense.config")

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = BASE_DIR / "uploads"
BACKUP_DIR = BASE_DIR / "backups"
MIGRATIONS_DIR = BASE_DIR / "migrations"

for _d in (DATA_DIR, UPLOAD_DIR, BACKUP_DIR):
    _d.mkdir(parents=True, exist_ok=True)


def _load_env_file() -> None:
    env_path = BASE_DIR.parent / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env_file()


class Settings:
    APP_NAME: str = "CivicSense AI"
    APP_VERSION: str = "3.0.0"
    ENV: str = os.getenv("CIVICSENSE_ENV", "development")

    # Database: PostgreSQL (PostGIS + pgvector) when DATABASE_URL is set, else local SQLite
    DATABASE_URL: str = os.getenv("DATABASE_URL", "")
    SQLITE_PATH: str = os.getenv("SQLITE_PATH", str(DATA_DIR / "civicsense.db"))

    # Security
    JWT_SECRET: str = os.getenv("JWT_SECRET_KEY") or secrets.token_urlsafe(32)
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = int(os.getenv("JWT_EXPIRE_MINUTES", "720"))
    CORS_ORIGINS: list[str] = [
        o.strip()
        for o in os.getenv(
            "CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173",
        ).split(",")
        if o.strip()
    ]
    RATE_LIMIT_PER_MINUTE: int = int(os.getenv("RATE_LIMIT_PER_MINUTE", "180"))
    MAX_UPLOAD_BYTES: int = int(os.getenv("MAX_UPLOAD_BYTES", str(5 * 1024 * 1024)))

    # Optional external LLM / STT keys (system works fully offline with local models too)
    OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
    USE_SENTENCE_TRANSFORMERS: bool = (
        os.getenv("USE_SENTENCE_TRANSFORMERS", "false").lower() == "true"
    )
    EMBEDDING_MODEL_NAME: str = os.getenv(
        "EMBEDDING_MODEL_NAME", "sentence-transformers/all-MiniLM-L6-v2"
    )


settings = Settings()

if settings.ENV == "production":
    _env_jwt = os.getenv("JWT_SECRET_KEY", "")
    if not _env_jwt or "replace-with" in _env_jwt or len(_env_jwt) < 32:
        _logger.warning(
            "PRODUCTION SECURITY NOTICE: JWT_SECRET_KEY is unset or too short (<32 chars); "
            "ephemeral/weak keys invalidate tokens on restart."
        )
