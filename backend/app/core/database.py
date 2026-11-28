from pathlib import Path
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, declarative_base
from app.core.config import settings


def _normalize_db_url(raw_url: str) -> str:
    url = raw_url.strip()
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    if url.startswith("sqlite:///") and ":memory:" not in url:
        sqlite_target = url[len("sqlite:///"):]
        Path(sqlite_target).parent.mkdir(parents=True, exist_ok=True)
    return url


_db_url = _normalize_db_url(settings.DATABASE_URL)
_is_sqlite = "sqlite" in _db_url

engine = create_engine(
    _db_url,
    connect_args={"check_same_thread": False} if _is_sqlite else {},
    **({} if _is_sqlite else {"pool_pre_ping": True, "pool_recycle": 300}),
)

# Enable WAL mode, synchronous NORMAL, and foreign keys for SQLite concurrency & durability
if _is_sqlite:
    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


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
