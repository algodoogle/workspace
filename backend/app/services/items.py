"""Create/change projects, columns, tasks and jobs. Shared by REST, MCP and triage."""
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import utcnow
from ..models import DEFAULT_COLUMNS, BoardColumn, Job, Project, Task
from .common import Invalid, apply_fields, get_live


def create_project(db: Session, data: dict[str, Any], columns: list[str] | None = None) -> Project:
    project = Project(**data)
    db.add(project)
    db.flush()
    specs = [(c, c.lower() == "done") for c in columns] if columns else list(DEFAULT_COLUMNS)
    for i, (name, is_done) in enumerate(specs):
        db.add(BoardColumn(project_id=project.id, name=name, position=float(i), is_done=is_done))
    db.flush()
    return project


def project_columns(db: Session, project_id: int) -> list[BoardColumn]:
    return list(
        db.scalars(
            select(BoardColumn)
            .where(BoardColumn.project_id == project_id, BoardColumn.deleted_at.is_(None))
            .order_by(BoardColumn.position, BoardColumn.id)
        )
    )


def _status_for_column(col: BoardColumn) -> str:
    if col.is_done:
        return "done"
    name = col.name.lower()
    if "progress" in name or "doing" in name:
        return "in_progress"
    if "hold" in name or "blocked" in name or "wait" in name:
        return "on_hold"
    return "todo"


def _column_for_status(cols: list[BoardColumn], status: str) -> BoardColumn | None:
    for col in cols:
        if _status_for_column(col) == status:
            return col
    return None


def _end_position(db: Session, column_id: int | None, project_id: int | None) -> float:
    q = select(func.max(Task.position)).where(Task.deleted_at.is_(None))
    q = q.where(Task.column_id == column_id) if column_id else q.where(Task.project_id.is_(None))
    current = db.scalar(q)
    return (current or 0) + 1


def _set_completion(task: Task) -> None:
    if task.status == "done" and task.completed_at is None:
        task.completed_at = utcnow()
    elif task.status != "done":
        task.completed_at = None


def create_task(db: Session, data: dict[str, Any]) -> Task:
    data = {k: v for k, v in data.items() if v is not None}
    task = Task(**data)
    if task.project_id:
        get_live(db, Project, task.project_id)
        task.domain = "project"
        cols = project_columns(db, task.project_id)
        if task.column_id:
            col = get_live(db, BoardColumn, task.column_id)
            if col.project_id != task.project_id:
                raise Invalid("column does not belong to project")
            task.status = _status_for_column(col)
        elif cols:
            col = _column_for_status(cols, task.status or "todo") or cols[0]
            task.column_id = col.id
            task.status = _status_for_column(col)
    else:
        task.column_id = None
    if task.job_id:
        get_live(db, Job, task.job_id)
        task.domain = "job"
    if data.get("position") is None:
        task.position = _end_position(db, task.column_id, task.project_id)
    _set_completion(task)
    db.add(task)
    db.flush()
    return task


def checklist_complete(checklist: list[dict] | None) -> bool:
    return bool(checklist) and all(item.get("done") for item in checklist)


def update_task(db: Session, task: Task, data: dict[str, Any]) -> Task:
    apply_fields(task, data)
    # Ticking the last checklist item finishes the card (moves it to the Done column).
    if "checklist" in data and checklist_complete(task.checklist) and task.status != "done" and "column_id" not in data:
        task.status = "done"
        data = {**data, "status": "done"}
    if "column_id" in data and task.column_id:
        col = get_live(db, BoardColumn, task.column_id)
        task.project_id = col.project_id
        task.status = _status_for_column(col)
    elif task.project_id and ("status" in data or "project_id" in data):
        cols = project_columns(db, task.project_id)
        col = _column_for_status(cols, task.status) or (cols[0] if cols else None)
        if col:
            task.column_id = col.id
            task.status = _status_for_column(col)
    if task.project_id is None:
        task.column_id = None
        if task.domain == "project":
            task.domain = "life"
    else:
        task.domain = "project"
    _set_completion(task)
    db.flush()
    return task


def move_task(db: Session, task: Task, column_id: int, position: float) -> Task:
    col = get_live(db, BoardColumn, column_id)
    task.column_id = col.id
    task.project_id = col.project_id
    task.position = position
    task.status = _status_for_column(col)
    _set_completion(task)
    db.flush()
    return task


def create_job(db: Session, data: dict[str, Any]) -> Job:
    job = Job(**{k: v for k, v in data.items() if v is not None})
    db.add(job)
    db.flush()
    return job
