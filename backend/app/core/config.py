import os
from typing import List
from pydantic import ConfigDict, Field
from pydantic_settings import BaseSettings

_DEV_DEFAULT_SECRET = "mandiflow_dev_only_ephemeral_secret_change_in_prod"


class Settings(BaseSettings):
    PROJECT_NAME: str = "MandiFlow OS"
    VERSION: str = "1.0.0"
    API_V1_STR: str = "/api/v1"
    APP_ENV: str = "development"  # development, test, production
    ALLOW_DEMO_SEED: bool = True
    DATABASE_URL: str = "sqlite:///./mandiflow.db"
    DB_POOL_SIZE: int = Field(16, ge=1, le=32)
    DB_POOL_TIMEOUT_SECONDS: float = Field(0.35, gt=0)
    API_MAX_IN_FLIGHT: int = Field(16, ge=1, le=32)
    API_MAX_WAITERS: int = Field(128, ge=0)
    API_QUEUE_TIMEOUT_SECONDS: float = Field(0.85, gt=0)
    SQLITE_BUSY_TIMEOUT_MS: int = Field(750, ge=1)
    SQLITE_WAL_CHECKPOINT_SECONDS: float = Field(5, gt=0)
    SQLITE_WAL_CHECKPOINT_BYTES: int = Field(16 * 1024 * 1024, ge=1)
    POSTGRES_LOCK_TIMEOUT_MS: int = Field(1000, ge=1)
    POSTGRES_STATEMENT_TIMEOUT_MS: int = Field(5000, ge=1)
    SECRET_KEY: str = _DEV_DEFAULT_SECRET
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 8  # 8 hours
    CORS_ORIGINS: List[str] = ["http://127.0.0.1:5173", "http://localhost:5173"]

    # Tally Integration Defaults
    TALLY_ENDPOINT: str = "http://localhost:9000"
    TALLY_SIMULATION_MODE: bool = True
    TALLY_COMPANY_NAME: str = "DELHI ELECTRICAL TRADERS"
    TALLY_SOURCE_STATE: str = "Delhi"
    TALLY_ALLOWLIST_HOSTS: List[str] = ["localhost", "127.0.0.1", "::1"]
    TALLY_TIMEOUT_SECONDS: float = 5.0
    TALLY_RETRY_POLL_SECONDS: int = 15
    TALLY_MAX_RETRY_ATTEMPTS: int = 10

    # Speech Recognition Defaults
    DEFAULT_SPEECH_LANG: str = "hi-IN"
    FALLBACK_SPEECH_LANG: str = "en-IN"
    STT_PROVIDER: str = "faster_whisper"
    WHISPER_MODEL_SIZE: str = "base"
    WHISPER_CACHE_DIR: str = "~/.cache/mandiflow/whisper"
    AUDIO_RETENTION_SECONDS: int = 0
    MAX_AUDIO_UPLOAD_BYTES: int = 15 * 1024 * 1024  # 15 MB
    MAX_IMAGE_UPLOAD_BYTES: int = 10 * 1024 * 1024  # 10 MB
    AI_MAX_CONCURRENT_JOBS: int = 2

    # WhatsApp Live Webhook Adapter (disabled unless configured)
    WHATSAPP_WEBHOOK_ENABLED: bool = False
    WHATSAPP_APP_SECRET: str = ""
    WHATSAPP_VERIFY_TOKEN: str = ""

    # Built Frontend SPA Serving (set in all-in-one Docker / HF Spaces)
    FRONTEND_DIST_DIR: str = ""

    # Free Offline Semantic Matcher (ONNX MiniLM with zero-network phonetic fallback)
    SEMANTIC_MODEL_ENABLED: bool = True
    SEMANTIC_MODEL_REPO: str = "Xenova/paraphrase-multilingual-MiniLM-L12-v2"
    SEMANTIC_CACHE_DIR: str = "~/.cache/mandiflow/semantic"

    model_config = ConfigDict(
        case_sensitive=True,
        env_file=(".env", "../.env") if os.environ.get("APP_ENV") != "test" else None,
        extra="ignore",
    )


def validate_runtime_security(cfg: Settings) -> None:
    """Refuse default dev secrets in production environments."""
    if cfg.APP_ENV == "production" and (not cfg.SECRET_KEY or cfg.SECRET_KEY == _DEV_DEFAULT_SECRET or len(cfg.SECRET_KEY) < 32):
        raise RuntimeError("Production APP_ENV requires a strong SECRET_KEY environment variable (>= 32 chars).")


def validate_safe_test_database_url(database_url: str) -> None:
    """Reject operational/development/remote database targets during automated test runs."""
    normalized = database_url.strip().lower()
    if (
        normalized.endswith("mandiflow.db")
        or "mandiflow_prod" in normalized
        or "postgresql" in normalized
        or normalized.startswith("postgres://")
        or "neon.tech" in normalized
        or "supabase" in normalized
    ):
        raise RuntimeError(
            f"Refusing to run tests against operational/dev/remote database URL: {database_url}"
        )


settings = Settings()
