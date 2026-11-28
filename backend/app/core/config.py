from pydantic import ConfigDict
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    PROJECT_NAME: str = "MandiFlow OS"
    VERSION: str = "1.0.0"
    API_V1_STR: str = "/api/v1"
    APP_ENV: str = "development"  # development, test, production
    ALLOW_DEMO_SEED: bool = True
    DATABASE_URL: str = "sqlite:///./mandiflow.db"
    SECRET_KEY: str = "mandiflow_wholesale_secret_key_delhi_ncr_2026"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 1 day

    # Tally Integration Defaults
    TALLY_ENDPOINT: str = "http://localhost:9000"
    TALLY_SIMULATION_MODE: bool = True

    # Speech Recognition Defaults
    DEFAULT_SPEECH_LANG: str = "hi-IN"
    FALLBACK_SPEECH_LANG: str = "en-IN"

    model_config = ConfigDict(case_sensitive=True)


def validate_safe_test_database_url(database_url: str) -> None:
    """Reject operational/development database targets during automated test runs."""
    normalized = database_url.strip().lower()
    if normalized.endswith("mandiflow.db") or "mandiflow_prod" in normalized:
        raise RuntimeError(
            f"Refusing to run tests against operational/dev database URL: {database_url}"
        )


settings = Settings()
