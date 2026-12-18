from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Versioned:
    """Columns every synced entity carries."""

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime)
    version: Mapped[int] = mapped_column(Integer, default=1)
    rev: Mapped[int] = mapped_column(Integer, default=0, index=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)


# Allowed values (validated in schemas)
PRIORITIES = ("low", "normal", "high", "urgent")
TASK_STATUSES = ("todo", "in_progress", "on_hold", "done")
DOMAINS = ("life", "project", "job")
PROJECT_STATUSES = ("active", "on_hold", "done")
JOB_STAGES = ("new", "applied", "interview", "followup", "closed")
FREQS = ("daily", "weekly", "monthly", "yearly")
ORIGINS = ("user", "claude", "inbox")
IDEA_STATUSES = ("open", "promoted", "archived")
TRIAGE_TYPES = ("life_task", "project_task", "job", "job_task", "idea", "project")
TRIAGE_STATUSES = ("pending", "approved", "discarded")
DEFAULT_COLUMNS = (("TODO", False), ("In Progress", False), ("On Hold", False), ("Done", True))


class Meta(Base):
    __tablename__ = "meta"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")


class Project(Versioned, Base):
    __tablename__ = "projects"
    name: Mapped[str] = mapped_column(String(200))
    description_md: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="active")
    priority: Mapped[str] = mapped_column(String(10), default="normal")
    next_action: Mapped[str] = mapped_column(String(300), default="")
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    url: Mapped[str] = mapped_column(String(500), default="")
    position: Mapped[float] = mapped_column(default=0)
    github_repo: Mapped[str] = mapped_column(String(200), default="")  # "owner/name", or "" for none
    github_sync: Mapped[bool] = mapped_column(Boolean, default=True)  # add new issues when the page is opened


class BoardColumn(Versioned, Base):
    __tablename__ = "columns"
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    position: Mapped[float] = mapped_column(default=0)
    is_done: Mapped[bool] = mapped_column(Boolean, default=False)


class Job(Versioned, Base):
    __tablename__ = "jobs"
    company: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(200), default="")
    url: Mapped[str] = mapped_column(String(500), default="")
    stage: Mapped[str] = mapped_column(String(20), default="new")
    priority: Mapped[str] = mapped_column(String(10), default="normal")
    next_action: Mapped[str] = mapped_column(String(300), default="")
    next_action_at: Mapped[datetime | None] = mapped_column(DateTime)
    applied_at: Mapped[date | None] = mapped_column(Date)
    contact: Mapped[str] = mapped_column(String(300), default="")
    notes_md: Mapped[str] = mapped_column(Text, default="")
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    position: Mapped[float] = mapped_column(default=0)


class RecurringRule(Versioned, Base):
    __tablename__ = "recurring_rules"
    title: Mapped[str] = mapped_column(String(300))
    description_md: Mapped[str] = mapped_column(Text, default="")
    domain: Mapped[str] = mapped_column(String(10), default="life")
    priority: Mapped[str] = mapped_column(String(10), default="normal")
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id"))
    freq: Mapped[str] = mapped_column(String(10), default="weekly")
    interval: Mapped[int] = mapped_column(Integer, default=1)
    anchor_date: Mapped[date] = mapped_column(Date)
    next_due: Mapped[date] = mapped_column(Date, index=True)
    last_done_at: Mapped[datetime | None] = mapped_column(DateTime)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Task(Versioned, Base):
    __tablename__ = "tasks"
    title: Mapped[str] = mapped_column(String(300))
    description_md: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="todo")
    priority: Mapped[str] = mapped_column(String(10), default="normal")
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    due_at: Mapped[datetime | None] = mapped_column(DateTime)  # local wall-clock time
    url: Mapped[str] = mapped_column(String(500), default="")
    domain: Mapped[str] = mapped_column(String(10), default="life")
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id"), index=True)
    column_id: Mapped[int | None] = mapped_column(ForeignKey("columns.id"))
    position: Mapped[float] = mapped_column(default=0)
    recurrence_id: Mapped[int | None] = mapped_column(ForeignKey("recurring_rules.id"))
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id"))
    origin: Mapped[str] = mapped_column(String(10), default="user")
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Tick-box subtasks: [{"text": str, "done": bool}, ...]
    checklist: Mapped[list[dict]] = mapped_column(JSON, default=list)
    # The GitHub issue this card came from: "owner/name#12" (lower case)
    github_ref: Mapped[str | None] = mapped_column(String(220), index=True)


class Idea(Versioned, Base):
    __tablename__ = "ideas"
    body_md: Mapped[str] = mapped_column(Text)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id"), index=True)
    status: Mapped[str] = mapped_column(String(10), default="open")
    origin: Mapped[str] = mapped_column(String(10), default="user")
    promoted_to_type: Mapped[str | None] = mapped_column(String(20))
    promoted_to_id: Mapped[int | None] = mapped_column(Integer)


class TriageItem(Versioned, Base):
    __tablename__ = "triage_items"
    source: Mapped[str] = mapped_column(String(10))  # email | claude
    source_ref: Mapped[str | None] = mapped_column(String(500))
    proposed_type: Mapped[str] = mapped_column(String(20))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(10), default="pending")
    reason: Mapped[str] = mapped_column(String(300), default="")
    snippet: Mapped[str] = mapped_column(Text, default="")
    received_at: Mapped[datetime | None] = mapped_column(DateTime)
    resolved_type: Mapped[str | None] = mapped_column(String(20))
    resolved_id: Mapped[int | None] = mapped_column(Integer)

    __table_args__ = (Index("ix_triage_source_ref", "source", "source_ref", unique=True),)


ENTITIES: dict[str, type[Versioned]] = {
    "projects": Project,
    "columns": BoardColumn,
    "tasks": Task,
    "jobs": Job,
    "recurring": RecurringRule,
    "ideas": Idea,
    "triage": TriageItem,
}
