"""Centralized configuration loaded from environment variables."""

from __future__ import annotations

import os
import secrets
from pathlib import Path
from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
load_dotenv(BACKEND_DIR / ".env")

APP_ENV = os.getenv("APP_ENV", "development").strip().lower()
IS_DEV = APP_ENV == "development"

DATA_DIR = BACKEND_DIR / "data" / "Mars-Shot-X-Dataset-"
TRAINED_MODELS_DIR = BACKEND_DIR / "trained_models"
EVALUATION_DIR = BACKEND_DIR / "evaluation"
PRIVATE_UPLOADS_DIR = BACKEND_DIR / "private_uploads"
STORAGE_DIR = BACKEND_DIR / "storage"
DEV_EMAIL_OUTBOX_DIR = STORAGE_DIR / "dev_email_outbox"

for _d in (TRAINED_MODELS_DIR, EVALUATION_DIR, PRIVATE_UPLOADS_DIR, STORAGE_DIR):
    _d.mkdir(parents=True, exist_ok=True)
if IS_DEV:
    DEV_EMAIL_OUTBOX_DIR.mkdir(parents=True, exist_ok=True)

HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8000"))

FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5173").strip().rstrip("/")
_raw_origins = os.getenv(
    "CORS_ORIGINS",
    f"{FRONTEND_URL},http://127.0.0.1:5173",
)
CORS_ORIGINS = list(dict.fromkeys(o.strip().rstrip("/") for o in _raw_origins.split(",") if o.strip()))


def _resolve_database_url(raw_url: str) -> str:
    """Resolve relative sqlite:///./file.db paths consistently against BACKEND_DIR."""
    cleaned = raw_url.strip()
    if cleaned.startswith("sqlite:///./"):
        rel_name = cleaned[len("sqlite:///./"):]
        return f"sqlite:///{(BACKEND_DIR / rel_name).resolve().as_posix()}"
    if cleaned == "sqlite:///brain_mri.db":
        return f"sqlite:///{(BACKEND_DIR / 'brain_mri.db').resolve().as_posix()}"
    return cleaned


DATABASE_URL = _resolve_database_url(
    os.getenv("DATABASE_URL", f"sqlite:///{(BACKEND_DIR / 'brain_mri.db').resolve().as_posix()}")
)

# JWT / Cookie Authentication
_env_secret = os.getenv("JWT_SECRET_KEY", "").strip()
_dev_secret_file = STORAGE_DIR / ".dev_jwt_secret"
if not _env_secret or _env_secret == "replace_with_secure_random_secret":
    if not IS_DEV:
        raise RuntimeError("JWT_SECRET_KEY must be set in production.")
    # Persist a local dev secret across restarts so sessions remain valid
    if _dev_secret_file.exists():
        JWT_SECRET_KEY = _dev_secret_file.read_text(encoding="utf-8").strip()
    else:
        JWT_SECRET_KEY = secrets.token_urlsafe(48)
        _dev_secret_file.write_text(JWT_SECRET_KEY, encoding="utf-8")
else:
    JWT_SECRET_KEY = _env_secret

JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "30"))
REFRESH_TOKEN_EXPIRE_DAYS = int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "7"))
PASSWORD_RESET_EXPIRE_MINUTES = int(os.getenv("PASSWORD_RESET_EXPIRE_MINUTES", "15"))

AUTH_COOKIE_NAME = "mri_access_token"
REFRESH_COOKIE_NAME = "mri_refresh_token"
CSRF_COOKIE_NAME = "mri_csrf_token"
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true" if IS_DEV else True
COOKIE_SAMESITE = os.getenv("COOKIE_SAMESITE", "lax").lower()

# Local email testing (dev only — Mailpit SMTP optional, otherwise file outbox)
SMTP_HOST = os.getenv("SMTP_HOST", "").strip()
SMTP_PORT = int(os.getenv("SMTP_PORT", "1025"))
SMTP_FROM = os.getenv("SMTP_FROM", "noreply@brain-mri-assistant.local").strip()

# Rate limiting
LOGIN_RATE_LIMIT_MAX = int(os.getenv("LOGIN_RATE_LIMIT_MAX", "10"))
LOGIN_RATE_LIMIT_WINDOW_SECONDS = int(os.getenv("LOGIN_RATE_LIMIT_WINDOW_SECONDS", "300"))
RESET_RATE_LIMIT_MAX = int(os.getenv("RESET_RATE_LIMIT_MAX", "5"))
RESET_RATE_LIMIT_WINDOW_SECONDS = int(os.getenv("RESET_RATE_LIMIT_WINDOW_SECONDS", "900"))

# Upload limits
MAX_UPLOAD_FILES = int(os.getenv("MAX_UPLOAD_FILES", "50"))
MAX_FILE_SIZE_MB = int(os.getenv("MAX_FILE_SIZE_MB", "10"))
MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024
MAX_TOTAL_UPLOAD_MB = int(os.getenv("MAX_TOTAL_UPLOAD_MB", "150"))
MAX_TOTAL_UPLOAD_BYTES = MAX_TOTAL_UPLOAD_MB * 1024 * 1024
MAX_ZIP_EXTRACT_MB = int(os.getenv("MAX_ZIP_EXTRACT_MB", "200"))
MAX_ZIP_EXTRACT_BYTES = MAX_ZIP_EXTRACT_MB * 1024 * 1024

# Flagging thresholds
FLAG_THRESHOLD = float(os.getenv("FLAG_THRESHOLD", "0.50"))
UNCERTAIN_LOW = float(os.getenv("UNCERTAIN_LOW", "0.40"))
UNCERTAIN_HIGH = float(os.getenv("UNCERTAIN_HIGH", "0.65"))

# Groq LLM (text summaries & judge evaluation ONLY — never images)
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip()
GROQ_JUDGE_MODEL = os.getenv("GROQ_JUDGE_MODEL", "qwen/qwen3.8-27b").strip()

SUPPORTED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff"}
SUPPORTED_DICOM_EXTENSIONS = {".dcm", ".dicom"}
SUPPORTED_NIFTI_EXTENSIONS = {".nii", ".nii.gz"}
SUPPORTED_ARCHIVE_EXTENSIONS = {".zip"}
SUPPORTED_ALL_EXTENSIONS = (
    SUPPORTED_IMAGE_EXTENSIONS
    | SUPPORTED_DICOM_EXTENSIONS
    | SUPPORTED_NIFTI_EXTENSIONS
    | SUPPORTED_ARCHIVE_EXTENSIONS
)

# Backwards-compatible aliases
UPLOADS_DIR = PRIVATE_UPLOADS_DIR
MAX_UPLOAD_SIZE_MB = MAX_TOTAL_UPLOAD_MB
MAX_UPLOAD_SIZE_BYTES = MAX_TOTAL_UPLOAD_BYTES
