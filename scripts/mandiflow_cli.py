#!/usr/bin/env python3
"""MandiFlow OS operational CLI: database setup, mode separation, and SQLite backup/restore."""
import argparse
import hashlib
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _sqlite_path_from_url(db_url: str) -> Path:
    if not db_url.startswith("sqlite:///"):
        raise ValueError(f"Only sqlite:/// URLs are supported by CLI backup/restore, got: {db_url}")
    raw = db_url[len("sqlite:///"):]
    p = Path(raw)
    return p if p.is_absolute() else (BACKEND / p).resolve()


def cmd_init_db(mode: str, db_path: str | None, distributor_code: str, distributor_name: str, owner_pin: str) -> None:
    if mode not in ("demo", "pilot", "test"):
        raise ValueError("mode must be one of: demo, pilot, test")

    target = Path(db_path).resolve() if db_path else (BACKEND / "mandiflow.db").resolve()
    if mode == "test" and target.name == "mandiflow.db":
        raise RuntimeError("Refusing to initialize mandiflow.db in test mode.")

    db_url = f"sqlite:///{target}"
    env = dict(os.environ)
    env["DATABASE_URL"] = db_url
    env["ALLOW_DEMO_SEED"] = "true" if mode == "demo" else "false"
    env["APP_ENV"] = "test" if mode == "test" else "development"

    alembic_bin = BACKEND / ".venv" / "bin" / "alembic"
    if not alembic_bin.exists():
        alembic_bin = Path(sys.executable).parent / "alembic"

    res = subprocess.run([str(alembic_bin), "upgrade", "head"], cwd=str(BACKEND), env=env)
    if res.returncode != 0:
        sys.exit(res.returncode)

    if str(BACKEND) not in sys.path:
        sys.path.insert(0, str(BACKEND))
    os.environ.update(env)

    if mode == "demo":
        from app.seed_data import seed_database
        seed_database()
        print(f"[init-db] Demo database ready at {target} (seeded sample catalog).")
    elif mode == "pilot":
        from app.core.database import SessionLocal
        from app.core.security import hash_pin
        from app.models.models import Distributor, User, Warehouse

        db = SessionLocal()
        try:
            dist = db.query(Distributor).filter(Distributor.code == distributor_code).first()
            if not dist:
                dist = Distributor(code=distributor_code, name=distributor_name, city="Delhi", state="Delhi")
                db.add(dist)
                db.flush()
            owner = db.query(User).filter(User.distributor_id == dist.id, User.username == "owner").first()
            if not owner:
                db.add(
                    User(
                        distributor_id=dist.id,
                        username="owner",
                        full_name="Business Owner",
                        role="owner",
                        pin_hash=hash_pin(owner_pin),
                    )
                )
            wh = db.query(Warehouse).filter(Warehouse.distributor_id == dist.id).first()
            if not wh:
                db.add(Warehouse(distributor_id=dist.id, code="MAIN", name="Main Godown", city="Delhi", address="Delhi"))
            db.commit()
        finally:
            db.close()
        print(f"[init-db] Clean pilot database ready at {target} for distributor {distributor_code} (no fake orders).")
    else:
        print(f"[init-db] Isolated test schema migrated at {target}.")


def cmd_backup(db_path: str, out_path: str) -> str:
    src = Path(db_path).resolve()
    if not src.exists():
        raise FileNotFoundError(f"Source database does not exist: {src}")
    dest = Path(out_path).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)

    with sqlite3.connect(str(src)) as src_conn, sqlite3.connect(str(dest)) as dst_conn:
        src_conn.backup(dst_conn)
        integrity = dst_conn.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise RuntimeError(f"Backup integrity check failed: {integrity}")

    digest = _sha256_file(dest)
    sha_file = Path(f"{dest}.sha256")
    sha_file.write_text(f"{digest}  {dest.name}\n", encoding="utf-8")
    print(f"[backup] Verified SQLite hot backup written to {dest} (sha256={digest})")
    return digest


def cmd_restore(backup_path: str, db_path: str) -> None:
    src = Path(backup_path).resolve()
    if not src.exists():
        raise FileNotFoundError(f"Backup file not found: {src}")
    sha_file = Path(f"{src}.sha256")
    if sha_file.exists():
        expected = sha_file.read_text(encoding="utf-8").strip().split()[0]
        actual = _sha256_file(src)
        if expected != actual:
            raise RuntimeError(f"Backup checksum mismatch: expected {expected}, got {actual}")

    with sqlite3.connect(str(src)) as check_conn:
        integrity = check_conn.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise RuntimeError(f"Backup integrity check failed before restore: {integrity}")

    dest = Path(db_path).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(src)) as src_conn, sqlite3.connect(str(dest)) as dst_conn:
        src_conn.backup(dst_conn)
    print(f"[restore] Restored verified backup {src} -> {dest}")


def main() -> None:
    parser = argparse.ArgumentParser(description="MandiFlow OS CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init-db", help="Migrate and initialize a demo, pilot, or test DB")
    p_init.add_argument("--mode", default="demo", choices=["demo", "pilot", "test"])
    p_init.add_argument("--db", default=None)
    p_init.add_argument("--distributor-code", default="PILOT-01")
    p_init.add_argument("--distributor-name", default="Pilot Electrical Wholesaler")
    p_init.add_argument("--owner-pin", default="9999")

    p_bkp = sub.add_parser("backup", help="Create checksummed online SQLite backup")
    p_bkp.add_argument("--db", required=True)
    p_bkp.add_argument("--out", required=True)

    p_rst = sub.add_parser("restore", help="Verify checksum/integrity and restore SQLite DB")
    p_rst.add_argument("--backup", required=True)
    p_rst.add_argument("--db", required=True)

    args = parser.parse_args()
    if args.command == "init-db":
        cmd_init_db(args.mode, args.db, args.distributor_code, args.distributor_name, args.owner_pin)
    elif args.command == "backup":
        cmd_backup(args.db, args.out)
    elif args.command == "restore":
        cmd_restore(args.backup, args.db)


if __name__ == "__main__":
    main()
