from datetime import date, datetime
from typing import Any, TypeVar
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import utcnow
from ..models import Versioned

T = TypeVar("T", bound=Versioned)


class NotFound(Exception):
    pass


class Conflict(Exception):
    """The client edited a stale version. Carries the current row."""

    def __init__(self, current: Versioned):
        super().__init__("version conflict")
        self.current = current


class Invalid(Exception):
    pass


def local_now() -> datetime:
    return datetime.now(ZoneInfo(get_settings().timezone)).replace(tzinfo=None)


def local_today() -> date:
    return local_now().date()


def local_to_utc(dt: datetime) -> datetime:
    """Naive local wall time -> naive UTC (how timestamps are stored)."""
    from datetime import timezone

    return dt.replace(tzinfo=ZoneInfo(get_settings().timezone)).astimezone(timezone.utc).replace(tzinfo=None)


def get_live(db: Session, model: type[T], id_: int) -> T:
    obj = db.get(model, id_)
    if obj is None or obj.deleted_at is not None:
        raise NotFound(f"{model.__name__} {id_} not found")
    return obj


def check_version(obj: Versioned, version: int | None) -> None:
    if version is not None and version != obj.version:
        raise Conflict(obj)


def apply_fields(obj: Versioned, data: dict[str, Any]) -> None:
    for key, value in data.items():
        if key in ("id", "version", "rev", "created_at", "updated_at", "deleted_at"):
            continue
        if hasattr(obj, key):
            setattr(obj, key, value)


def soft_delete(obj: Versioned) -> None:
    obj.deleted_at = utcnow()


def first_line(text: str, limit: int = 300) -> str:
    for line in text.splitlines():
        line = line.strip().lstrip("#").strip()
        if line:
            return line[:limit]
    return text.strip()[:limit] or "Untitled"
