"""Engine, sessions, and the global revision counter used for sync.

Every flush that inserts or changes a versioned row takes one new value from the
`rev` counter, stamps it on those rows, bumps their `version`, and (after commit)
tells the SSE broadcaster. Nothing here runs on a timer.
"""
from collections.abc import Iterator
from datetime import datetime, timezone

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from .config import get_settings


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def make_engine(url: str):
    is_sqlite = url.startswith("sqlite")
    engine = create_engine(
        url,
        connect_args={"check_same_thread": False, "timeout": 15} if is_sqlite else {},
    )
    if is_sqlite:
        @event.listens_for(engine, "connect")
        def _pragmas(dbapi_conn, _record):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.close()
    return engine


engine = make_engine(get_settings().db_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def configure(url: str) -> None:
    """Point the app at another database (used by tests)."""
    global engine
    engine = make_engine(url)
    SessionLocal.configure(bind=engine)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _next_rev(session: Session) -> int:
    row = session.execute(
        text("UPDATE meta SET value = CAST(value AS INTEGER) + 1 WHERE key = 'rev' RETURNING value")
    ).first()
    if row is None:
        session.execute(text("INSERT INTO meta (key, value) VALUES ('rev', '1')"))
        return 1
    return int(row[0])


def announce_change(session: Session) -> None:
    """Take a new revision for a change outside the versioned rows, so clients pull it."""
    session.info["rev"] = _next_rev(session)


@event.listens_for(Session, "before_flush")
def _stamp_revisions(session: Session, _ctx, _instances) -> None:
    from .models import Versioned

    new = [o for o in session.new if isinstance(o, Versioned)]
    dirty = [o for o in session.dirty if isinstance(o, Versioned) and session.is_modified(o)]
    if not new and not dirty:
        return
    rev = _next_rev(session)
    now = utcnow()
    for obj in new:
        obj.rev = rev
        obj.version = 1
        obj.created_at = obj.created_at or now
        obj.updated_at = now
    for obj in dirty:
        obj.rev = rev
        obj.version = (obj.version or 0) + 1
        obj.updated_at = now
    session.info["rev"] = rev


@event.listens_for(Session, "after_commit")
def _announce(session: Session) -> None:
    rev = session.info.pop("rev", None)
    if rev is not None:
        from .events import broadcaster

        broadcaster.publish(rev)


@event.listens_for(Session, "after_rollback")
def _forget(session: Session) -> None:
    session.info.pop("rev", None)
