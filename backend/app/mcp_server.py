"""MCP server for Claude Code.

Read tools expose projects, boards, ideas, the Today queue and jobs.
Write tools never delete anything. By default (MCP_DIRECT_WRITES=false) new tasks
from Claude go to the Triage Queue for the user to approve; with direct writes
on, add_task writes straight to a board column.
"""
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from sqlalchemy import select

from .config import get_settings
from .db import SessionLocal
from .models import Job, Project, Task
from .services import items, triage, views
from .services.common import Invalid, NotFound, get_live

mcp = MCPServer(
    name="workspace",
    instructions=(
        "Personal workspace: life tasks, project Kanban boards, ideas and a job search pipeline. "
        "Start with list_projects, then get_project_context for the project you are working on. "
        "Use propose_task to suggest work; it lands in the user's Triage Queue for approval. "
        "Only call add_task when the user explicitly asks you to add a task to the board. "
        "Never assume a task was accepted until the user says so."
    ),
)


def _project(db, project: str | int) -> Project:
    p = views.find_project(db, project)
    if p is None:
        raise ValueError(f"No single project matches {project!r}. Call list_projects for ids.")
    return p


@mcp.tool()
def list_projects(include_done: bool = False) -> list[dict[str, Any]]:
    """List projects with id, name, status, priority, next action and open/done task counts."""
    with SessionLocal() as db:
        out = []
        for p in views.portfolio(db)["projects"]:
            if include_done or p["status"] != "done":
                out.append({k: p[k] for k in ("id", "name", "status", "priority", "next_action", "tags", "url", "counts")})
        return out


@mcp.tool()
def get_project_context(project: str) -> str:
    """Full brief for one project (name or id): description, Kanban columns with tasks and
    their descriptions, and the project's Ideas/Notes. Returns markdown."""
    with SessionLocal() as db:
        board = views.project_board(db, _project(db, project))
        return views.project_context_markdown(board)


@mcp.tool()
def get_project_board(project: str) -> dict[str, Any]:
    """Structured JSON of one project's board: project, columns, tasks, ideas."""
    with SessionLocal() as db:
        return views.project_board(db, _project(db, project))


@mcp.tool()
def get_today() -> dict[str, Any]:
    """The user's Today queue: open chores/errands, things due today or overdue, due recurring
    prompts, and job follow-ups due."""
    with SessionLocal() as db:
        return views.today_queue(db)


@mcp.tool()
def list_jobs(include_closed: bool = False) -> list[dict[str, Any]]:
    """Job search pipeline entries (stage: new, applied, interview, followup, closed)."""
    with SessionLocal() as db:
        q = select(Job).where(Job.deleted_at.is_(None))
        if not include_closed:
            q = q.where(Job.stage != "closed")
        return [views.dump(j) for j in db.scalars(q.order_by(Job.position, Job.id))]


@mcp.tool()
def search(query: str) -> dict[str, Any]:
    """Search projects, tasks, jobs and ideas by text."""
    with SessionLocal() as db:
        return views.search(db, query, limit=25)


@mcp.tool()
def propose_task(
    title: str,
    project: str | None = None,
    description_md: str = "",
    priority: Literal["low", "normal", "high", "urgent"] = "normal",
    tags: list[str] | None = None,
    reason: str = "",
) -> dict[str, Any]:
    """Suggest a task. It goes to the user's Triage Queue (not the board) until they approve it.
    Give project (name or id) for a project subtask; omit it for a standalone life task."""
    with SessionLocal() as db:
        payload: dict[str, Any] = {
            "title": title,
            "description_md": description_md,
            "priority": priority,
            "tags": tags or [],
        }
        kind = "life_task"
        if project:
            payload["project_id"] = _project(db, project).id
            kind = "project_task"
        item = triage.stage(db, source="claude", proposed_type=kind, payload=payload, reason=reason or "Proposed by Claude Code")
        db.commit()
        return {"staged": True, "triage_id": item.id, "note": "Waiting in the Triage Queue for the user's approval."}


@mcp.tool()
def add_task(
    title: str,
    project: str,
    column: str | None = None,
    description_md: str = "",
    priority: Literal["low", "normal", "high", "urgent"] = "normal",
    tags: list[str] | None = None,
) -> dict[str, Any]:
    """Add a subtask directly to a project's board. Only use when the user explicitly asked you
    to add it. If the server has direct writes turned off, the task is staged in Triage instead."""
    if not get_settings().mcp_direct_writes:
        result = propose_task(title, project, description_md, priority, tags, reason="add_task (direct writes off)")
        result["note"] = "Direct writes are off on this server, so the task was staged in the Triage Queue."
        return result
    with SessionLocal() as db:
        p = _project(db, project)
        column_id = None
        if column:
            for c in items.project_columns(db, p.id):
                if c.name.lower() == column.lower():
                    column_id = c.id
            if column_id is None:
                raise ValueError(f"No column named {column!r} in {p.name}")
        task = items.create_task(
            db,
            {
                "title": title,
                "description_md": description_md,
                "priority": priority,
                "tags": tags or [],
                "project_id": p.id,
                "column_id": column_id,
                "origin": "claude",
            },
        )
        db.commit()
        return {"added": True, "task": views.dump(task)}


@mcp.tool()
def add_idea(body_md: str, project: str | None = None, tags: list[str] | None = None) -> dict[str, Any]:
    """Save a note or idea to a project's Ideas/Notes tab (or the global Idea Inbox if no project).
    Ideas are not tasks; the user promotes them later."""
    from .models import Idea

    with SessionLocal() as db:
        idea = Idea(body_md=body_md, tags=tags or [], origin="claude",
                    project_id=_project(db, project).id if project else None)
        db.add(idea)
        db.commit()
        return {"saved": True, "idea": views.dump(idea)}


@mcp.tool()
def update_task_status(task_id: int, status: Literal["todo", "in_progress", "on_hold", "done"]) -> dict[str, Any]:
    """Change a task's status (moves it to the matching board column). Use when the user tells
    you a task is started or finished."""
    with SessionLocal() as db:
        try:
            task = get_live(db, Task, task_id)
        except NotFound as e:
            raise ValueError(str(e)) from e
        try:
            items.update_task(db, task, {"status": status})
        except Invalid as e:
            raise ValueError(str(e)) from e
        db.commit()
        return {"updated": True, "task": views.dump(task)}
