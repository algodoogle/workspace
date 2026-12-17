"""MCP server for Claude Code.

Read tools expose projects, boards, tasks, ideas, the Today queue, jobs and the email feed.
refresh_inbox runs the same read-only mailbox check as the Refresh button.

Writes: by default (MCP_DIRECT_WRITES=false) add_task stages tasks in the Triage Queue for
the user to approve, and the other direct writes (update_task, remove_task, approving or
discarding email-feed items) are refused. With direct writes on, Claude can do all of them;
Claude Code still asks the user before each tool call unless they allowed it. remove_task is
a soft delete.
"""
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import ValidationError
from sqlalchemy import func, select

from .config import get_settings
from .db import SessionLocal
from .models import BoardColumn, Job, Project, Task, TriageItem
from .schemas import ChecklistItem, TaskCreate, TaskUpdate
from .services import items, triage, views
from .services.common import Invalid, NotFound, get_live, soft_delete

mcp = MCPServer(
    name="workspace",
    instructions=(
        "Personal workspace: life tasks, project Kanban boards, ideas, a job search pipeline and an "
        "email feed. For project work, start with list_projects, then get_project_context for the "
        "project you are working on. "
        "Email: refresh_inbox checks the mailbox (read-only) and stages one suggested task per new "
        "email; list_inbox shows them; sort each with approve_inbox_item (optionally retitled or "
        "filed on a project board) or discard_inbox_items for mail that needs nothing. "
        "Tasks: list_tasks / get_task read them; add_task, update_task and remove_task change them. "
        "Use propose_task to suggest work the user did not ask for; it waits in the Triage Queue. "
        "Only add, change, remove, approve or discard when the user asked you to. "
        "If a write tool says direct writes are off, tell the user (MCP_DIRECT_WRITES=true)."
    ),
)


def _project(db, project: str | int) -> Project:
    p = views.find_project(db, project)
    if p is None:
        raise ToolError(f"No single project matches {project!r}. Call list_projects for ids.")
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


def _require_writes(action: str) -> None:
    if not get_settings().mcp_direct_writes:
        raise ToolError(
            f"{action} changes the workspace directly, which is turned off on this server. "
            "Ask the user to set MCP_DIRECT_WRITES=true, or use propose_task instead."
        )


def _get(db, model, id_: int):
    try:
        return get_live(db, model, id_)
    except NotFound as e:
        raise ToolError(str(e)) from e


def _column(db, p: Project, name: str) -> BoardColumn:
    for c in items.project_columns(db, p.id):
        if c.name.lower() == name.strip().lower():
            return c
    names = ", ".join(c.name for c in items.project_columns(db, p.id))
    raise ToolError(f"No column named {name!r} in {p.name}. Columns: {names}")


def _errors(e: ValidationError) -> str:
    return "; ".join(f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in e.errors())


def _task_data(
    title: str,
    description_md: str,
    priority: str,
    tags: list[str] | None,
    due_at: str | None,
    url: str,
    checklist: list[str] | None,
    domain: str,
) -> dict[str, Any]:
    data: dict[str, Any] = {
        "title": title,
        "description_md": description_md,
        "priority": priority,
        "tags": tags or [],
        "url": url,
        "domain": domain,
        "checklist": [{"text": t, "done": False} for t in checklist or [] if t.strip()],
    }
    if due_at:
        data["due_at"] = due_at
    try:
        TaskCreate(**data)
    except ValidationError as e:
        raise ToolError(_errors(e)) from e
    return data


def _task_summary(t: Task, projects: dict[int, str], columns: dict[int, str]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": t.id,
        "title": t.title,
        "status": t.status,
        "priority": t.priority,
        "domain": t.domain,
        "project": projects.get(t.project_id) if t.project_id else None,
        "project_id": t.project_id,
        "column": columns.get(t.column_id) if t.column_id else None,
        "due_at": t.due_at.isoformat() if t.due_at else None,
        "tags": t.tags or [],
        "origin": t.origin,
        "version": t.version,
    }
    if t.checklist:
        out["checklist"] = f"{sum(1 for c in t.checklist if c.get('done'))}/{len(t.checklist)}"
    if t.url:
        out["url"] = t.url
    return out


def _names(db) -> tuple[dict[int, str], dict[int, str]]:
    projects = {p.id: p.name for p in db.scalars(select(Project))}
    columns = {c.id: c.name for c in db.scalars(select(BoardColumn))}
    return projects, columns


# --- tasks -----------------------------------------------------------------------------------
@mcp.tool()
def propose_task(
    title: str,
    project: str | None = None,
    description_md: str = "",
    priority: Literal["low", "normal", "high", "urgent"] = "normal",
    tags: list[str] | None = None,
    reason: str = "",
    due_at: str | None = None,
    url: str = "",
    checklist: list[str] | None = None,
    domain: Literal["life", "job"] = "life",
) -> dict[str, Any]:
    """Suggest a task. It goes to the user's Triage Queue (not the board) until they approve it.
    Give project (name or id) for a project subtask; omit it for a standalone life (or job) task.
    due_at is an ISO date or datetime in the user's local time. checklist is a list of subtask texts."""
    payload = _task_data(title, description_md, priority, tags, due_at, url, checklist, domain)
    with SessionLocal() as db:
        kind = "job_task" if domain == "job" else "life_task"
        if project:
            payload["project_id"] = _project(db, project).id
            payload["domain"] = "project"
            kind = "project_task"
        item = triage.stage(db, source="claude", proposed_type=kind, payload=payload, reason=reason or "Proposed by Claude Code")
        db.commit()
        return {"staged": True, "triage_id": item.id, "note": "Waiting in the Triage Queue for the user's approval."}


@mcp.tool()
def add_task(
    title: str,
    project: str | None = None,
    column: str | None = None,
    description_md: str = "",
    priority: Literal["low", "normal", "high", "urgent"] = "normal",
    tags: list[str] | None = None,
    due_at: str | None = None,
    url: str = "",
    checklist: list[str] | None = None,
    domain: Literal["life", "job"] = "life",
) -> dict[str, Any]:
    """Add a task directly. With project (name or id) it goes on that project's Kanban board
    (column by name, default the first); without one it is a standalone life (or job) to-do.
    due_at is an ISO date or datetime in the user's local time. checklist is a list of subtask texts.
    Only use when the user asked you to add it. If the server has direct writes turned off, the
    task is staged in Triage instead."""
    if not get_settings().mcp_direct_writes:
        result = propose_task(title, project, description_md, priority, tags, "add_task (direct writes off)",
                              due_at, url, checklist, domain)
        result["note"] = "Direct writes are off on this server, so the task was staged in the Triage Queue."
        return result
    data = _task_data(title, description_md, priority, tags, due_at, url, checklist, domain)
    with SessionLocal() as db:
        if project:
            p = _project(db, project)
            data["project_id"] = p.id
            if column:
                data["column_id"] = _column(db, p, column).id
        elif column:
            raise ToolError("column needs a project")
        data["origin"] = "claude"
        try:
            task = items.create_task(db, TaskCreate(**data).model_dump())
        except Invalid as e:
            raise ToolError(str(e)) from e
        db.commit()
        return {"added": True, "task": views.dump(task)}


@mcp.tool()
def list_tasks(
    project: str | None = None,
    status: Literal["todo", "in_progress", "on_hold", "done"] | None = None,
    domain: Literal["life", "project", "job"] | None = None,
    tag: str | None = None,
    include_done: bool = False,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """List tasks (compact: no descriptions; use get_task for one in full). Filter by project
    (name or id), status, domain (life = standalone to-dos, project = board cards, job) or tag.
    Done tasks are left out unless include_done is true or status is "done"."""
    with SessionLocal() as db:
        q = select(Task).where(Task.deleted_at.is_(None))
        if project:
            q = q.where(Task.project_id == _project(db, project).id)
        if domain:
            q = q.where(Task.domain == domain)
        if status:
            q = q.where(Task.status == status)
        elif not include_done:
            q = q.where(Task.status != "done")
        rows = db.scalars(q.order_by(Task.project_id, Task.position, Task.id)).all()
        if tag:
            rows = [t for t in rows if tag.lower() in (x.lower() for x in t.tags or [])]
        projects, columns = _names(db)
        return [_task_summary(t, projects, columns) for t in rows[: max(1, min(limit, 500))]]


@mcp.tool()
def get_task(task_id: int) -> dict[str, Any]:
    """One task in full: description, checklist, due date, project and column."""
    with SessionLocal() as db:
        t = _get(db, Task, task_id)
        projects, columns = _names(db)
        out = views.dump(t)
        out["project"] = projects.get(t.project_id) if t.project_id else None
        out["column"] = columns.get(t.column_id) if t.column_id else None
        return out


@mcp.tool()
def update_task(
    task_id: int,
    title: str | None = None,
    description_md: str | None = None,
    status: Literal["todo", "in_progress", "on_hold", "done"] | None = None,
    priority: Literal["low", "normal", "high", "urgent"] | None = None,
    due_at: str | None = None,
    tags: list[str] | None = None,
    url: str | None = None,
    project: str | None = None,
    column: str | None = None,
    checklist: list[ChecklistItem] | None = None,
    add_checklist_items: list[str] | None = None,
) -> dict[str, Any]:
    """Edit a task. Only the fields you pass change. due_at="" clears the due date. project="none"
    takes a card off its board (it becomes a life to-do); project=<name or id> moves it to that
    board; column=<name> moves it within its board. checklist replaces the whole checklist
    (each item {text, done}); add_checklist_items appends unticked items."""
    _require_writes("update_task")
    with SessionLocal() as db:
        task = _get(db, Task, task_id)
        data: dict[str, Any] = {}
        for key, value in (("title", title), ("description_md", description_md), ("status", status),
                           ("priority", priority), ("tags", tags), ("url", url)):
            if value is not None:
                data[key] = value
        if due_at is not None:
            data["due_at"] = due_at or None
        board = task.project_id and db.get(Project, task.project_id)
        if project is not None:
            if project.strip().lower() in ("", "none", "null"):
                data["project_id"] = None
                board = None
            else:
                board = _project(db, project)
                data["project_id"] = board.id
        if column:
            if not board:
                raise ToolError("column needs the task to be on a project board (pass project)")
            data["column_id"] = _column(db, board, column).id
        if checklist is not None or add_checklist_items:
            items_ = [c.model_dump() for c in checklist] if checklist is not None else list(task.checklist or [])
            items_ += [{"text": t, "done": False} for t in add_checklist_items or [] if t.strip()]
            data["checklist"] = items_
        if not data:
            raise ToolError("Nothing to change: pass at least one field.")
        try:
            clean = TaskUpdate(**data).model_dump(exclude_unset=True)
        except ValidationError as e:
            raise ToolError(_errors(e)) from e
        try:
            items.update_task(db, task, clean)
        except (Invalid, NotFound) as e:
            raise ToolError(str(e)) from e
        db.commit()
        return {"updated": True, "task": views.dump(task)}


@mcp.tool()
def remove_task(task_id: int) -> dict[str, Any]:
    """Remove a task from the workspace (from its board or the to-do list). Only when the user
    asked for it. The row is soft-deleted, so it can still be recovered from the database."""
    _require_writes("remove_task")
    with SessionLocal() as db:
        task = _get(db, Task, task_id)
        soft_delete(task)
        db.commit()
        return {"removed": True, "task_id": task.id, "title": task.title}


# --- email inbox / Triage Queue --------------------------------------------------------------
def _inbox_item(t: TriageItem, full: bool) -> dict[str, Any]:
    sender = subject = ""
    body = t.snippet or ""
    if t.source == "email":
        head, _, body = body.partition("\n\n")
        sender, _, subject = head.partition("\n")
    suggestion = dict(t.payload or {})
    if not full:
        for key in ("description_md", "notes_md", "body_md"):
            if len(suggestion.get(key) or "") > 300:
                suggestion[key] = suggestion[key][:300] + "…"
    out: dict[str, Any] = {
        "triage_id": t.id,
        "source": t.source,
        "status": t.status,
        "received_at": t.received_at.isoformat() if t.received_at else None,
        "from": sender,
        "subject": subject,
        "body": body if full else body[:400],
        "suggested_type": t.proposed_type,
        "suggestion": suggestion,
        "reason": t.reason,
    }
    if t.status == "approved":
        out["created"] = {"type": t.resolved_type, "id": t.resolved_id}
    return out


@mcp.tool()
def inbox_status() -> dict[str, Any]:
    """Whether email is connected (Gmail or IMAP), the mailbox, when it was last checked, and how
    many items are waiting in the email feed / Triage Queue."""
    from .mail.scan import scan_status

    with SessionLocal() as db:
        return scan_status(db)


@mcp.tool()
def refresh_inbox(unread_only: bool = False) -> dict[str, Any]:
    """Check the mailbox now (read-only) and stage a suggested task for each new email in the
    email feed. A normal check skips emails it has seen before. unread_only=true rechecks every
    unread inbox message instead, even ones seen earlier: pending or discarded suggestions are
    replaced with fresh ones and come back as pending; only emails already approved are left
    alone. Then call list_inbox to sort them."""
    from .mail.scan import ScanError, scan_inbox

    with SessionLocal() as db:
        try:
            result = scan_inbox(db, unread=unread_only)
        except ScanError as e:
            raise ToolError(str(e)) from e
        result.pop("requests", None)
        result.pop("imap_commands", None)
        result["pending"] = db.scalar(
            select(func.count()).select_from(TriageItem).where(
                TriageItem.status == "pending", TriageItem.deleted_at.is_(None)
            )
        )
        return result


@mcp.tool()
def list_inbox(
    status: Literal["pending", "approved", "discarded", "all"] = "pending",
    source: Literal["email", "claude", "all"] = "email",
    limit: int = 50,
) -> list[dict[str, Any]]:
    """The email feed: each staged email with sender, subject, the start of the body, and the
    suggested task (type, title, priority, due date...). source="claude" lists your own
    proposals instead; "all" lists both. Newest first. Use get_inbox_item for the full email,
    then approve_inbox_item or discard_inbox_items to sort it."""
    with SessionLocal() as db:
        q = select(TriageItem).where(TriageItem.deleted_at.is_(None))
        if status != "all":
            q = q.where(TriageItem.status == status)
        if source != "all":
            q = q.where(TriageItem.source == source)
        q = q.order_by(TriageItem.received_at.desc().nulls_last(), TriageItem.id.desc())
        return [_inbox_item(t, full=False) for t in db.scalars(q.limit(max(1, min(limit, 200))))]


@mcp.tool()
def get_inbox_item(triage_id: int) -> dict[str, Any]:
    """One email-feed / Triage item in full: the email text as scanned and the whole suggestion."""
    with SessionLocal() as db:
        return _inbox_item(_get(db, TriageItem, triage_id), full=True)


_TASK_KINDS = ("life_task", "project_task", "job_task")


def _convert(data: dict[str, Any], old: str, new: str) -> dict[str, Any]:
    """Carry the main text across when an item changes type, so the new type validates."""
    title = data.get("title") or data.get("company") or data.get("name") or ""
    if data.get("role") and "company" in data:
        title = f"{data.get('company')}: {data['role']}"
    text = data.get("description_md") or data.get("notes_md") or data.get("body_md") or ""
    if new in _TASK_KINDS:
        data.setdefault("title", title or "Email")
        data.setdefault("description_md", text)
        if new == "job_task":
            data["domain"] = "job"
        elif new == "life_task":
            data["domain"] = "life"
    elif new == "job":
        data.setdefault("company", title or "Unknown")
        data.setdefault("notes_md", text)
    elif new == "idea":
        data.setdefault("body_md", f"{title}\n\n{text}".strip())
    elif new == "project":
        data.setdefault("name", title or "New project")
        data.setdefault("description_md", text)
    if new != "project_task":
        data.pop("project_id", None)
        data.pop("column_id", None)
    return data


@mcp.tool()
def approve_inbox_item(
    triage_id: int,
    type: Literal["life_task", "project_task", "job_task", "job", "idea", "project"] | None = None,
    project: str | None = None,
    column: str | None = None,
    title: str | None = None,
    description_md: str | None = None,
    priority: Literal["low", "normal", "high", "urgent"] | None = None,
    due_at: str | None = None,
    tags: list[str] | None = None,
) -> dict[str, Any]:
    """Accept an email-feed / Triage item: creates the suggested task (or job, idea, project),
    exactly as the user's Add button does. Override anything first: type, title (for a job:
    the company), description, priority, due_at (ISO, local time; "" clears), tags. Pass project
    (name or id), and optionally column, to file it on that project's Kanban board."""
    _require_writes("approve_inbox_item")
    with SessionLocal() as db:
        item = _get(db, TriageItem, triage_id)
        kind = type or ("project_task" if project and item.proposed_type in _TASK_KINDS else item.proposed_type)
        data = _convert(dict(item.payload or {}), item.proposed_type, kind)
        if kind == "project_task":
            if project:
                p = _project(db, project)
                data["project_id"] = p.id
                data.pop("column_id", None)
                if column:
                    data["column_id"] = _column(db, p, column).id
            elif not data.get("project_id"):
                raise ToolError("project_task needs a project (name or id)")
        if title is not None:
            data["company" if kind == "job" else "name" if kind == "project" else "title"] = title
        if description_md is not None:
            data["notes_md" if kind == "job" else "body_md" if kind == "idea" else "description_md"] = description_md
        if priority is not None:
            data["priority"] = priority
        if tags is not None:
            data["tags"] = tags
        if due_at is not None:
            data["due_at"] = due_at or None
        try:
            created = triage.approve(db, item, kind, data)
        except Invalid as e:
            raise ToolError(str(e)) from e
        except ValidationError as e:
            raise ToolError(_errors(e)) from e
        db.commit()
        return {"approved": True, "triage_id": item.id, "created_type": item.resolved_type, "created": views.dump(created)}


@mcp.tool()
def discard_inbox_items(triage_ids: list[int]) -> dict[str, Any]:
    """Dismiss one or more email-feed / Triage items (nothing is created). Discarded emails are
    remembered, so a normal check never suggests them again; a recheck of unread mail
    (refresh_inbox unread_only=true) brings back any that are still unread. Nothing in the
    mailbox itself changes."""
    _require_writes("discard_inbox_items")
    done: list[int] = []
    skipped: dict[int, str] = {}
    with SessionLocal() as db:
        for tid in triage_ids:
            item = db.get(TriageItem, tid)
            if item is None or item.deleted_at is not None:
                skipped[tid] = "not found"
            elif item.status != "pending":
                skipped[tid] = f"already {item.status}"
            else:
                triage.discard(db, item)
                done.append(tid)
        db.commit()
    return {"discarded": done, "skipped": skipped}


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
            raise ToolError(str(e)) from e
        try:
            items.update_task(db, task, {"status": status})
        except Invalid as e:
            raise ToolError(str(e)) from e
        db.commit()
        return {"updated": True, "task": views.dump(task)}
