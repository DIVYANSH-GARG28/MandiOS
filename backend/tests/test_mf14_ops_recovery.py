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
