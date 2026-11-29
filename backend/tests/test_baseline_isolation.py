import os
import subprocess
import sys
import tempfile
from pathlib import Path
import pytest
from sqlalchemy import create_engine, inspect

from app.core.config import settings, validate_safe_test_database_url
from app.core.database import engine


def test_unsafe_database_targets_rejected():
    with pytest.raises(RuntimeError, match="Refusing to run tests"):
        validate_safe_test_database_url("sqlite:///./mandiflow.db")
    with pytest.raises(RuntimeError, match="Refusing to run tests"):
        validate_safe_test_database_url("sqlite:////tmp/mandiflow_prod.db")


def test_active_test_engine_is_isolated():
    assert "mandiflow.db" not in str(engine.url)
    assert settings.APP_ENV == "test"


def test_isolated_alembic_migration_upgrade():
    backend_dir = Path(__file__).resolve().parent.parent
    alembic_bin = backend_dir / ".venv" / "bin" / "alembic"
    with tempfile.TemporaryDirectory(prefix="mf_alembic_") as tmpdir:
        db_file = Path(tmpdir) / "alembic_verify.db"
        cmd = [
            str(alembic_bin),
            "-x",
            f"sqlalchemy.url=sqlite:///{db_file}",
            "upgrade",
            "head",
        ]
        # Pass override via temporary alembic config wrapper or env
        env = os.environ.copy()
        env["PATH"] = str(backend_dir / ".venv" / "Scripts") + os.pathsep + str(backend_dir / ".venv" / "bin") + os.pathsep + env.get("PATH", "")
        db_uri = f"sqlite:///{db_file.as_posix()}"
        env["DATABASE_URL"] = db_uri
        res = subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    "from alembic.config import Config; from alembic import command; "
                    f"cfg = Config('alembic.ini'); cfg.set_main_option('sqlalchemy.url', '{db_uri}'); "
                    "command.upgrade(cfg, 'head')"
                ),
            ],
            cwd=str(backend_dir),
            env=env,
            capture_output=True,
            text=True,
        )
        assert res.returncode == 0, res.stderr
        mig_engine = create_engine(f"sqlite:///{db_file}")
        tables = set(inspect(mig_engine).get_table_names())
        mig_engine.dispose()
        assert {"users", "warehouses", "customers", "products", "inventory", "orders", "order_items", "approval_requests", "tally_queue", "audit_logs"}.issubset(tables)
