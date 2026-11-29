import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
CLI = ROOT / "scripts" / "mandiflow_cli.py"


def test_mf14_cli_mode_separation_and_backup_restore_drill(tmp_path):
    pilot_db = tmp_path / "pilot.db"
    backup_db = tmp_path / "backups" / "pilot_backup.db"
    restored_db = tmp_path / "restored.db"

    # 1. Initialize clean pilot database (migrated schema, owner account created, 0 sample orders)
    r_init = subprocess.run(
        [
            sys.executable,
            str(CLI),
            "init-db",
            "--mode",
            "pilot",
            "--db",
            str(pilot_db),
            "--distributor-code",
            "NCR-PILOT",
            "--distributor-name",
            "Delhi Lighting House",
            "--owner-pin",
            "7777",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "Clean pilot database ready" in r_init.stdout

    with sqlite3.connect(str(pilot_db)) as conn:
        dist_count = conn.execute("SELECT COUNT(*) FROM distributors WHERE code='NCR-PILOT'").fetchone()[0]
        order_count = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
        assert dist_count == 1
        assert order_count == 0
        conn.execute("INSERT INTO audit_logs (distributor_id, entity_type, action, details) VALUES (1, 'SYSTEM', 'PILOT_DRILL', 'Backup test marker')")
        conn.commit()

    # 2. Hot online backup with SHA-256 verification file
    subprocess.run(
        [sys.executable, str(CLI), "backup", "--db", str(pilot_db), "--out", str(backup_db)],
        capture_output=True,
        text=True,
        check=True,
    )
    sha_file = Path(f"{backup_db}.sha256")
    assert backup_db.exists()
    assert sha_file.exists()

    # 3. Restore to fresh target DB and verify marker + integrity
    subprocess.run(
        [sys.executable, str(CLI), "restore", "--backup", str(backup_db), "--db", str(restored_db)],
        capture_output=True,
        text=True,
        check=True,
    )
    with sqlite3.connect(str(restored_db)) as conn:
        marker = conn.execute("SELECT details FROM audit_logs WHERE action='PILOT_DRILL'").fetchone()
        assert marker is not None and marker[0] == "Backup test marker"

    # 4. Tamper with SHA checksum -> restore MUST refuse corrupted backup
    sha_file.write_text("0000000000000000000000000000000000000000000000000000000000000000  pilot_backup.db\n")
    r_bad = subprocess.run(
        [sys.executable, str(CLI), "restore", "--backup", str(backup_db), "--db", str(restored_db)],
        capture_output=True,
        text=True,
    )
    assert r_bad.returncode != 0
    assert "checksum mismatch" in r_bad.stderr.lower() or "checksum mismatch" in r_bad.stdout.lower()

    # 5. Test mode must refuse mandiflow.db
    r_unsafe = subprocess.run(
        [sys.executable, str(CLI), "init-db", "--mode", "test", "--db", str(ROOT / "backend" / "mandiflow.db")],
        capture_output=True,
        text=True,
    )
    assert r_unsafe.returncode != 0


def test_mf14_spa_serving_and_hf_spaces_contract(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app.core.config import settings
    from app.main import app

    fake_dist = tmp_path / "dist"
    (fake_dist / "assets").mkdir(parents=True)
    (fake_dist / "index.html").write_text("<html><body>MandiFlow SPA OK</body></html>", encoding="utf-8")
    (fake_dist / "assets" / "app.js").write_text("console.log('ok');", encoding="utf-8")

    monkeypatch.setattr(settings, "FRONTEND_DIST_DIR", str(fake_dist))
    client = TestClient(app)

    r_root = client.get("/")
    assert r_root.status_code == 200
    assert "MandiFlow SPA OK" in r_root.text

    r_asset = client.get("/assets/app.js")
    assert r_asset.status_code == 200
    assert "console.log" in r_asset.text

    r_health = client.get("/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "ok"

    # Unmatched /api routes must never return SPA HTML
    r_api_404 = client.get("/api/v1/nonexistent-endpoint")
    assert r_api_404.status_code == 404

    dockerfile_text = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "EXPOSE 7860" in dockerfile_text
    assert "PORT=7860" in dockerfile_text
    assert "useradd -m -u 1000 user" in dockerfile_text
    assert "libgl1" in dockerfile_text
    readme_head = (ROOT / "README.md").read_text(encoding="utf-8")[:250]
    assert "sdk: docker" in readme_head
    assert "app_port: 7860" in readme_head


def test_mf14_ensure_initial_owner_and_postgres_url_normalization(tmp_path, monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.core.database import Base, normalize_db_url
    from app.main import ensure_initial_owner
    from app.models.models import Order, Product, User

    # Both standard PostgreSQL URI schemes use the installed psycopg driver.
    for scheme in ("postgres", "postgresql"):
        url = normalize_db_url(f"{scheme}://u:p@host:5432/db?sslmode=require")
        assert url.drivername == "postgresql+psycopg"
        assert url.query["sslmode"] == "require"

    # Test DB safety rejects Neon/Supabase/PostgreSQL URLs
    import pytest
    from app.core.config import validate_safe_test_database_url
    with pytest.raises(RuntimeError):
        validate_safe_test_database_url("postgresql://user:pass@ep-demo.aws.neon.tech/neondb?sslmode=require")

    empty_db = tmp_path / "empty_pilot.db"
    eng = create_engine(f"sqlite:///{empty_db}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    TempSession = sessionmaker(autocommit=False, autoflush=False, bind=eng)
    monkeypatch.setattr("app.main.SessionLocal", TempSession)

    ensure_initial_owner()

    db = TempSession()
    try:
        users = db.query(User).all()
        assert len(users) == 1
        assert users[0].username == "owner"
        assert users[0].role == "owner"
        assert db.query(Product).count() == 0
        assert db.query(Order).count() == 0
    finally:
        db.close()
