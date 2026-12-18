"""Pydantic request/response models.

Each entity has a Create model and an Update model (all fields optional plus the
`version` the client last saw, for optimistic concurrency) and an Out model.
"""
from datetime import date, datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, create_model

Priority = Literal["low", "normal", "high", "urgent"]
TaskStatus = Literal["todo", "in_progress", "on_hold", "done"]
Domain = Literal["life", "project", "job"]
ProjectStatus = Literal["active", "on_hold", "done"]
JobStage = Literal["new", "applied", "interview", "followup", "closed"]
Freq = Literal["daily", "weekly", "monthly", "yearly"]
Origin = Literal["user", "claude", "inbox"]
IdeaStatus = Literal["open", "promoted", "archived"]
TriageType = Literal["life_task", "project_task", "job", "job_task", "idea", "project"]
Tags = list[str]


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime | None = None
    updated_at: datetime | None = None
    version: int
    rev: int
    deleted_at: datetime | None = None


def make_update(name: str, create: type[BaseModel]) -> type[BaseModel]:
    fields: dict[str, Any] = {
        k: (Optional[f.annotation], None) for k, f in create.model_fields.items()  # noqa: UP045
    }
    fields["version"] = (Optional[int], None)  # noqa: UP045
    return create_model(name, **fields)


# --- Projects -----------------------------------------------------------------
class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description_md: str = ""
    status: ProjectStatus = "active"
    priority: Priority = "normal"
    next_action: str = ""
    tags: Tags = []
    url: str = ""
    position: float = 0
    github_repo: str = ""  # a GitHub link or "owner/name"; stored as "owner/name"
    github_sync: bool = True


ProjectUpdate = make_update("ProjectUpdate", ProjectCreate)


class ProjectOut(_Out, ProjectCreate):
    pass


class GithubImport(BaseModel):
    repo: str = Field(min_length=1, max_length=500)
    name: str = ""  # defaults to the repository's name


# --- Columns ------------------------------------------------------------------
class ColumnCreate(BaseModel):
    project_id: int
    name: str = Field(min_length=1, max_length=80)
    position: float = 0
    is_done: bool = False


ColumnUpdate = make_update("ColumnUpdate", ColumnCreate)


class ColumnOut(_Out, ColumnCreate):
    pass


# --- Tasks --------------------------------------------------------------------
class ChecklistItem(BaseModel):
    text: str = Field(min_length=1, max_length=300)
    done: bool = False


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description_md: str = ""
    status: TaskStatus = "todo"
    priority: Priority = "normal"
    tags: Tags = []
    due_at: datetime | None = None
    url: str = ""
    domain: Domain = "life"
    project_id: int | None = None
    column_id: int | None = None
    position: float | None = None
    recurrence_id: int | None = None
    job_id: int | None = None
    origin: Origin = "user"
    checklist: list[ChecklistItem] = []


TaskUpdate = make_update("TaskUpdate", TaskCreate)


class TaskOut(_Out, TaskCreate):
    position: float = 0
    completed_at: datetime | None = None
    github_ref: str | None = None


class TaskMove(BaseModel):
    column_id: int
    position: float
    version: int | None = None


# --- Jobs ---------------------------------------------------------------------
class JobCreate(BaseModel):
    company: str = Field(min_length=1, max_length=200)
    role: str = ""
    url: str = ""
    stage: JobStage = "new"
    priority: Priority = "normal"
    next_action: str = ""
    next_action_at: datetime | None = None
    applied_at: date | None = None
    contact: str = ""
    notes_md: str = ""
    tags: Tags = []
    position: float = 0


JobUpdate = make_update("JobUpdate", JobCreate)


class JobOut(_Out, JobCreate):
    pass


# --- Recurring ----------------------------------------------------------------
class RecurringCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description_md: str = ""
    domain: Domain = "life"
    priority: Priority = "normal"
    tags: Tags = []
    project_id: int | None = None
    freq: Freq = "weekly"
    interval: int = Field(default=1, ge=1, le=365)
    anchor_date: date
    next_due: date | None = None  # defaults to anchor_date
    active: bool = True


RecurringUpdate = make_update("RecurringUpdate", RecurringCreate)


class RecurringOut(_Out, RecurringCreate):
    next_due: date
    last_done_at: datetime | None = None


# --- Ideas --------------------------------------------------------------------
class IdeaCreate(BaseModel):
    body_md: str = Field(min_length=1)
    tags: Tags = []
    project_id: int | None = None
    status: IdeaStatus = "open"
    origin: Origin = "user"


IdeaUpdate = make_update("IdeaUpdate", IdeaCreate)


class IdeaOut(_Out, IdeaCreate):
    promoted_to_type: str | None = None
    promoted_to_id: int | None = None


class PromoteRequest(BaseModel):
    target: Literal["project_task", "life_task", "job_task", "project", "job"]
    title: str | None = None  # defaults to the idea's first line
    project_id: int | None = None  # for project_task
    column_id: int | None = None
    version: int | None = None


# --- Triage -------------------------------------------------------------------
class TriageCreate(BaseModel):
    source: Literal["email", "claude"] = "claude"
    source_ref: str | None = None
    proposed_type: TriageType
    payload: dict[str, Any] = {}
    reason: str = ""
    snippet: str = ""
    received_at: datetime | None = None


class TriageUpdate(BaseModel):
    proposed_type: TriageType | None = None
    payload: dict[str, Any] | None = None
    version: int | None = None


class TriageOut(_Out, TriageCreate):
    status: str
    resolved_type: str | None = None
    resolved_id: int | None = None


class TriageApprove(BaseModel):
    proposed_type: TriageType | None = None
    payload: dict[str, Any] | None = None  # edited payload overrides the stored one
    version: int | None = None


# --- Tags ---------------------------------------------------------------------
class TagRef(BaseModel):
    name: str = Field(min_length=1)


class TagRename(TagRef):
    new_name: str


class TagColor(TagRef):
    color: str  # palette name, #rrggbb, or "" for automatic


class LoginRequest(BaseModel):
    token: str
