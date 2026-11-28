import os
import tempfile
from pathlib import Path
import pytest

# Establish isolated temporary database target BEFORE importing app modules
_TEST_TMP_DIR = tempfile.TemporaryDirectory(prefix="mandiflow_pytest_")
_TEST_DB_PATH = Path(_TEST_TMP_DIR.name) / "test_isolated.db"
os.environ["APP_ENV"] = "test"
os.environ["ALLOW_DEMO_SEED"] = "false"
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DB_PATH}"

from app.core.config import settings, validate_safe_test_database_url  # noqa: E402
from app.core.database import Base, engine  # noqa: E402
from app.core.security import reset_login_throttle_for_tests  # noqa: E402

validate_safe_test_database_url(settings.DATABASE_URL)


@pytest.fixture(scope="session", autouse=True)
def isolated_test_database():
    """Create schema on isolated temp DB and clean up after test session."""
    validate_safe_test_database_url(str(engine.url))
    Base.metadata.create_all(bind=engine)
    yield
    engine.dispose()
    _TEST_TMP_DIR.cleanup()


@pytest.fixture(autouse=True)
def clear_throttle():
    reset_login_throttle_for_tests()
    yield
    reset_login_throttle_for_tests()


def login_headers(client, username: str = "operator", pin: str = "1234") -> dict[str, str]:
    res = client.post("/api/v1/auth/login", json={"username": username, "pin": pin})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}
