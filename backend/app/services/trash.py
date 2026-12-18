"""Soft-deleted rows: list them and bring them back."""
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import ENTITIES, BoardColumn, Project, Task, Versioned
from .common import Invalid, NotFound, first_line
from .items import _column_for_status, project_columns

RESTORABLE = ("projects", "columns", "tasks", "jobs", "recurring", "ideas")


def _title(row: Any) -> str:
    for field in ("title", "name", "company"):
        if hasattr(row, field):
            return getattr(row, field)
    return first_line(row.body_md, 140)


def list_deleted(db: Session, limit: int = 100) -> list[dict[str, Any]]:
    names = {id_: name for id_, name in db.execute(select(Project.id, Project.name))}
    rows: list[dict[str, Any]] = []
    for entity in RESTORABLE:
        model = ENTITIES[entity]
        q = select(model).where(model.deleted_at.is_not(None)).order_by(model.deleted_at.desc()).limit(limit)
        rows += [
            {
                "entity": entity,
                "id": r.id,
                "title": _title(r),
                "project": names.get(getattr(r, "project_id", None)),
                "deleted_at": r.deleted_at,
            }
            for r in db.scalars(q)
        ]
    rows.sort(key=lambda r: r["deleted_at"], reverse=True)
    return rows[:limit]


def restore(db: Session, model: type[Versioned], id_: int) -> Versioned:
    row = db.get(model, id_)
    if row is None:
        raise NotFound(f"{model.__name__} {id_} not found")
    if row.deleted_at is None:
        return row
    project_id = getattr(row, "project_id", None)
    if project_id is not None:
        project = db.get(Project, project_id)
        if project is None or project.deleted_at is not None:
            raise Invalid(f'Restore its project "{project.name if project else project_id}" first')
    row.deleted_at = None
    if isinstance(row, Task) and project_id is not None:
        col = db.get(BoardColumn, row.column_id) if row.column_id else None
        if col is None or col.deleted_at is not None:
            # Its column is gone: use the one that matches its status.
            cols = project_columns(db, project_id)
            col = _column_for_status(cols, row.status) or (cols[0] if cols else None)
            row.column_id = col.id if col else None
    db.flush()
    return row
