"""SQLite + SQLAlchemy 1.4/2.0-compatible database setup with non-destructive migrations."""

from __future__ import annotations

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import declarative_base, sessionmaker

from app.config import DATABASE_URL

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(
    DATABASE_URL,
    connect_args=connect_args,
    future=False,
)

if DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def run_migrations() -> None:
    """Apply safe, idempotent SQLite migrations while preserving all existing rows."""
    if not DATABASE_URL.startswith("sqlite"):
        return
    with engine.begin() as conn:
        cols = {
            row[1]
            for row in conn.execute(text("PRAGMA table_info(users)")).fetchall()
        }
        if not cols:
            return
        if "full_name" not in cols:
            conn.execute(text("ALTER TABLE users ADD COLUMN full_name VARCHAR(120)"))
            conn.execute(text("UPDATE users SET full_name = display_name WHERE full_name IS NULL"))
        if "updated_at" not in cols:
            conn.execute(text("ALTER TABLE users ADD COLUMN updated_at DATETIME"))
            conn.execute(text("UPDATE users SET updated_at = created_at WHERE updated_at IS NULL"))
        # Backfill any NULL full_name rows cleanly
        conn.execute(
            text("UPDATE users SET full_name = display_name WHERE full_name IS NULL OR TRIM(full_name) = ''")
        )
        conn.execute(
            text("UPDATE users SET updated_at = created_at WHERE updated_at IS NULL")
        )


def init_db() -> None:
    from app.models import db_models  # noqa: F401
    Base.metadata.create_all(bind=engine)
    run_migrations()
