"""Application configuration loaded from environment variables."""

from __future__ import annotations

import logging
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("devi.config")

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"
DATA_DIR = Path(os.getenv("DEVI_DATA_DIR", str(BASE_DIR / "data")))
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", str(BASE_DIR / "uploads")))
TWILIO_AUDIO_DIR = Path(os.getenv("TWILIO_AUDIO_DIR", str(BASE_DIR / "static" / "twilio_audio")))

DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
TWILIO_AUDIO_DIR.mkdir(parents=True, exist_ok=True)

APP_ENV = os.getenv("APP_ENV", "demo").strip().lower()

DEFAULT_SQLITE_URL = f"sqlite:///{DATA_DIR / 'devi.db'}"
DATABASE_URL = os.getenv("DATABASE_URL", DEFAULT_SQLITE_URL).strip() or DEFAULT_SQLITE_URL

# Normalize postgres:// to postgresql+psycopg:// for SQLAlchemy 2.x + psycopg3
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL[len("postgres://") :]
elif DATABASE_URL.startswith("postgresql://") and "+psycopg" not in DATABASE_URL:
    DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL[len("postgresql://") :]

_env_secret = os.getenv("AUTH_SECRET_KEY", "").strip()
if _env_secret:
    AUTH_SECRET_KEY = _env_secret
else:
    AUTH_SECRET_KEY = secrets.token_hex(32)
    logger.warning(
        "AUTH_SECRET_KEY is not set; generated an ephemeral per-process secret key. "
        "Set AUTH_SECRET_KEY in .env for persistent sessions across restarts."
    )

TOKEN_TTL_SECONDS = int(os.getenv("TOKEN_TTL_SECONDS", "28800"))
MAX_REPORT_UPLOAD_BYTES = int(os.getenv("MAX_REPORT_UPLOAD_BYTES", str(10 * 1024 * 1024)))

PROJECT_ID_EN = os.getenv("GOOGLE_CLOUD_PROJECT", "").strip()
PROJECT_ID_KN = os.getenv("GOOGLE_CLOUD_PROJECT_KN", "").strip()
SARVAM_API_KEY = os.getenv("SARVAM_API_KEY", "").strip()
GOOGLE_APPLICATION_CREDENTIALS = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()

SEED_DEMO_DATA = os.getenv("SEED_DEMO_DATA", "true").strip().lower() in ("1", "true", "yes")
SKIP_WHISPER_PRELOAD = os.getenv("DEVI_SKIP_WHISPER_PRELOAD", "false").strip().lower() in (
    "1",
    "true",
    "yes",
)


def is_dialogflow_configured(language: str = "en") -> bool:
    """Return True if Dialogflow project and credentials appear configured for the language."""
    project = PROJECT_ID_KN if language == "kn" else PROJECT_ID_EN
    if not project:
        return False
    if GOOGLE_APPLICATION_CREDENTIALS and not Path(GOOGLE_APPLICATION_CREDENTIALS).exists():
        # Check relative to BASE_DIR as well
        if not (BASE_DIR / GOOGLE_APPLICATION_CREDENTIALS).exists():
            return False
    return True


def is_sarvam_configured() -> bool:
    """Return True if Sarvam API key is configured."""
    return bool(SARVAM_API_KEY)
