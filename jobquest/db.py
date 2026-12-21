"""SQLAlchemy engines, session helpers, and schema creation.

Each person's data is its own SQLite database. The desktop app has one person, whose database is
DB_PATH. A shared host (see hosting.py) keeps everyone else under DATA_DIR/people/<id>/, and the
signed-in person, or the person a background job works for, decides which one `session_scope()` opens.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from . import config


class Base(DeclarativeBase):
    pass


def _sqlite_pragmas(dbapi_conn, _record) -> None:  # type: ignore[no-untyped-def]
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA foreign_keys=ON")
    cur.close()


def make_engine(path: Path) -> Engine:
    made = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False, "timeout": 30})
    event.listen(made, "connect", _sqlite_pragmas)
    return made


engine = make_engine(config.DB_PATH)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


@dataclass(eq=False)
class Tenant:
    """Whose data: 0 is the desktop app's person, who is also a shared host's owner."""

    id: int
    folder: Path
    engine: Engine
    factory: sessionmaker


OWNER = Tenant(0, config.DATA_DIR, engine, SessionLocal)
_current: ContextVar[Tenant | None] = ContextVar("jobquest_tenant", default=None)
_tenants: dict[int, Tenant] = {0: OWNER}
_tenants_lock = threading.Lock()


def tenant() -> Tenant:
    """Who the current request or background job is working for (the owner unless set)."""
    return _current.get() or OWNER


def tenant_by_id(tenant_id: int) -> Tenant:
    """Someone's own database on a shared host, created and brought up to date on first use."""
    if tenant_id == 0:
        return OWNER
    with _tenants_lock:
        found = _tenants.get(tenant_id)
        if found is None:
            folder = config.DATA_DIR / "people" / str(tenant_id)
            folder.mkdir(parents=True, exist_ok=True)
            made = make_engine(folder / config.DB_PATH.name)
            prepare(made)
            found = _tenants[tenant_id] = Tenant(tenant_id, folder, made, sessionmaker(made, expire_on_commit=False))
        return found


@contextmanager
def acting_for(who: Tenant) -> Iterator[Tenant]:
    """Run the block (and any asyncio task it starts) against `who`'s data."""
    token = _current.set(who)
    try:
        yield who
    finally:
        _current.reset(token)


def forget_tenant(tenant_id: int) -> None:
    """Close someone's database (before their folder is deleted)."""
    with _tenants_lock:
        gone = _tenants.pop(tenant_id, None) if tenant_id else None
    if gone is not None:
        gone.engine.dispose()


@contextmanager
def session_scope() -> Iterator[Session]:
    session = tenant().factory()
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
    ("jobs", "also_at", "JSON"),
    ("jobs", "simhash", "VARCHAR(16)"),
    ("jobs", "fit", "JSON"),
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


def prepare(target: Engine) -> None:
    """Create a person's tables (or add what's new since their database was made)."""
    from . import models  # noqa: F401  (register tables)
    from .services import builder, forge, interview, journal, people, scout, tracker  # noqa: F401  (their tables)
    from .services.squire import store as _squire_store  # noqa: F401

    # WAL is stored in the database file, so set it once here rather than on every connection
    # (switching journal mode needs exclusive access and can fail while anything else is open).
    raw = target.raw_connection()
    try:
        cur = raw.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.close()
    finally:
        raw.close()
    Base.metadata.create_all(target)
    add_missing_columns(target)
    _rekey_jobs(target)


def _rekey_jobs(target: Engine) -> None:
    """0.14: duplicate spotting got smarter (services/dedupe.py), so stored jobs get the new keys once, keeping
    old listings recognizable. SQLite's user_version records that it's done."""
    from .services import dedupe

    try:
        with target.begin() as conn:
            if (conn.exec_driver_sql("PRAGMA user_version").scalar() or 0) >= 1:
                return
            rows = conn.exec_driver_sql("SELECT id, company, title, location, remote, dedupe_key FROM jobs").all()
            updates = [(dedupe.key(company, title, location, None if remote is None else bool(remote)), job_id) for job_id, company, title, location, remote, old in rows
                       if not (old or "").startswith("manual|")]  # fmt: skip
            if updates:
                conn.exec_driver_sql("UPDATE jobs SET dedupe_key = ? WHERE id = ?", updates)
            conn.exec_driver_sql("PRAGMA user_version = 1")
    except Exception:  # never stop JobQuest from starting over this; it tries again next time
        logging.getLogger(__name__).exception("Couldn't update stored jobs to the new duplicate keys")


def init_db() -> None:
    config.ensure_dirs()
    prepare(engine)
