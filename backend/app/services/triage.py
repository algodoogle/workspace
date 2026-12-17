"""Triage Queue: staged items (from inbox scans or Claude) wait here for approval."""
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Idea, TriageItem, Versioned
from ..schemas import IdeaCreate, JobCreate, ProjectCreate, TaskCreate
from .common import Invalid
from .items import create_job, create_project, create_task


def stage(
    db: Session,
    *,
    source: str,
    proposed_type: str,
    payload: dict[str, Any],
    source_ref: str | None = None,
    reason: str = "",
    snippet: str = "",
    received_at=None,
) -> TriageItem | None:
    """Add a pending item. Returns None if this source_ref was already seen (dedupe)."""
    if source_ref:
        existing = db.scalar(
            select(TriageItem).where(TriageItem.source == source, TriageItem.source_ref == source_ref)
        )
        if existing is not None:
            return None
    item = TriageItem(
        source=source,
        source_ref=source_ref,
        proposed_type=proposed_type,
        payload=payload,
        reason=reason[:300],
        snippet=snippet[:4000],
        received_at=received_at,
        status="pending",
    )
    db.add(item)
    db.flush()
    return item


def _origin(item: TriageItem) -> str:
    return "inbox" if item.source == "email" else "claude"


def approve(
    db: Session, item: TriageItem, proposed_type: str | None = None, payload: dict[str, Any] | None = None
) -> Versioned:
    if item.status != "pending":
        raise Invalid(f"triage item is already {item.status}")
    kind = proposed_type or item.proposed_type
    data = dict(payload if payload is not None else item.payload or {})
    origin = _origin(item)
    result: Versioned
    if kind in ("life_task", "project_task", "job_task"):
        data.setdefault("domain", {"life_task": "life", "project_task": "project", "job_task": "job"}[kind])
        data["origin"] = origin
        if kind == "project_task" and not data.get("project_id"):
            raise Invalid("project_task needs payload.project_id")
        fields = TaskCreate(**data).model_dump()
        result = create_task(db, fields)
        resolved = "task"
    elif kind == "job":
        result = create_job(db, JobCreate(**data).model_dump())
        resolved = "job"
    elif kind == "project":
        result = create_project(db, ProjectCreate(**data).model_dump())
        resolved = "project"
    elif kind == "idea":
        data["origin"] = origin
        result = Idea(**IdeaCreate(**data).model_dump())
        db.add(result)
        db.flush()
        resolved = "idea"
    else:
        raise Invalid(f"unknown type {kind}")
    item.proposed_type = kind
    item.payload = data
    item.status = "approved"
    item.resolved_type = resolved
    item.resolved_id = result.id
    db.flush()
    return result


def discard(db: Session, item: TriageItem) -> TriageItem:
    """Kept (not deleted) so a normal inbox check never suggests the same email again."""
    if item.status != "pending":
        raise Invalid(f"triage item is already {item.status}")
    item.status = "discarded"
    db.flush()
    return item
