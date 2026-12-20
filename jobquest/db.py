"""SQLAlchemy engine, session helpers, and schema creation."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from . import config


class Base(DeclarativeBase):
    pass


engine = create_engine(
    f"sqlite:///{config.DB_PATH}",
    connect_args={"check_same_thread": False, "timeout": 30},
)


@event.listens_for(engine, "connect")
def _sqlite_pragmas(dbapi_conn, _record) -> None:  # type: ignore[no-untyped-def]
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA foreign_keys=ON")
    cur.close()


SessionLocal = sessionmaker(engine, expire_on_commit=False)


@contextmanager
def session_scope() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


# Columns added after a table first shipped. create_all() creates missing *tables* but never alters
# existing ones, so older databases get these added here. Append only; never edit or reorder.
ADDED_COLUMNS: list[tuple[str, str, str]] = [
    ("profile", "contact", "JSON"),
    ("jobs", "brief", "JSON"),
    ("jobs", "pass_reason", "VARCHAR(32)"),
    ("interview_preps", "calls", "JSON"),
    ("jobs", "applied_at", "DATETIME"),
    ("jobs", "close_reason", "VARCHAR(16)"),
    ("jobs", "offer", "JSON"),
]


def add_missing_columns(target: Engine) -> list[str]:
    added = []
    with target.begin() as conn:
        for table, column, sql_type in ADDED_COLUMNS:
            existing = {row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})")}
            if existing and column not in existing:
                conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {column} {sql_type}")
                added.append(f"{table}.{column}")
    return added


def init_db() -> None:
    from . import models  # noqa: F401  (register tables)
    from .services import builder, forge, interview, journal, people, scout, tracker  # noqa: F401  (their tables)
    from .services.squire import store as _squire_store  # noqa: F401

    config.ensure_dirs()
    # WAL is stored in the database file, so set it once here rather than on every connection
    # (switching journal mode needs exclusive access and can fail while anything else is open).
    raw = engine.raw_connection()
    try:
        cur = raw.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.close()
    finally:
        raw.close()
    Base.metadata.create_all(engine)
    add_missing_columns(engine)
