import sqlite3
from contextlib import closing
from pathlib import Path
from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, TimeoutError as PoolTimeout
from sqlalchemy.orm import sessionmaker, declarative_base
from sqlalchemy.pool import StaticPool
from app.core.config import settings


def normalize_db_url(raw_url: str):
    url = make_url(raw_url.strip())
    if url.drivername in ("postgres", "postgresql"):
        url = url.set(drivername="postgresql+psycopg")
    return url


_db_url = normalize_db_url(settings.DATABASE_URL)
_is_sqlite = _db_url.get_backend_name() == "sqlite"
_sqlite_file = (
    Path(_db_url.database).resolve()
    if _is_sqlite and _db_url.database not in (None, "", ":memory:") and not _db_url.query.get("uri")
    else None
)
if _sqlite_file:
    _sqlite_file.parent.mkdir(parents=True, exist_ok=True)

_pool_options = {
    "pool_size": settings.DB_POOL_SIZE,
    "max_overflow": 0,
    "pool_timeout": settings.DB_POOL_TIMEOUT_SECONDS,
}
if _is_sqlite:
    _connect_args = {"check_same_thread": False, "timeout": settings.SQLITE_BUSY_TIMEOUT_MS / 1000}
    if _db_url.database in (None, "", ":memory:"):
        _pool_options = {"poolclass": StaticPool}
else:
    _connect_args = {
        "connect_timeout": 3,
        "options": (
            f"-c lock_timeout={settings.POSTGRES_LOCK_TIMEOUT_MS} "
            f"-c statement_timeout={settings.POSTGRES_STATEMENT_TIMEOUT_MS} "
            "-c idle_in_transaction_session_timeout=15000 -c timezone=UTC"
        ),
    }
    _pool_options.update(pool_pre_ping=True, pool_recycle=300)

engine = create_engine(_db_url, connect_args=_connect_args, **_pool_options)

# Enable WAL mode, synchronous NORMAL, and foreign keys for SQLite concurrency & durability
if _is_sqlite:
    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        # Avoid rewriting the journal mode each time the pool opens a connection.
        if cursor.execute("PRAGMA journal_mode").fetchone()[0] != "wal":
            cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

def get_db():
    with SessionLocal() as db:
        yield db


def is_database_busy(exc: Exception) -> bool:
    if isinstance(exc, PoolTimeout):
        return True
    if not isinstance(exc, DBAPIError):
        return False
    code = getattr(exc.orig, "sqlite_errorcode", 0)
    return (code & 0xff) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) or getattr(
        exc.orig, "sqlstate", None
    ) in {"55P03", "40P01", "40001", "57014"}


def checkpoint_sqlite_wal() -> None:
    if _sqlite_file is None:
        return
    wal = _sqlite_file.with_name(_sqlite_file.name + "-wal")
    try:
        if wal.stat().st_size < settings.SQLITE_WAL_CHECKPOINT_BYTES:
            return
    except FileNotFoundError:
        return
    # Separate, non-pooled connection. Never wait on an active reader or writer.
    with closing(sqlite3.connect(_sqlite_file.as_uri() + "?mode=rw", uri=True, timeout=0, isolation_level=None)) as maintenance:
        busy, frames, checkpointed = maintenance.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchone()
        if not busy and frames == checkpointed:
            maintenance.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()


def begin_immediate_write(db) -> None:
    """Acquire an immediate SQLite write lock before read-validate-write sections."""
    bind = db.get_bind()
    if bind is None or bind.dialect.name != "sqlite":
        return
    if db.in_transaction():
        # End an idle implicit DEFERRED read transaction safely before acquiring IMMEDIATE lock.
        if not (db.new or db.dirty or db.deleted):
            db.rollback()
        else:
            return
    db.connection().exec_driver_sql("BEGIN IMMEDIATE")
