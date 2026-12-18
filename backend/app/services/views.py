"""Read-only views: portfolio, today queue, project context, search, sync."""
import re
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..models import ENTITIES, BoardColumn, Idea, Job, Project, RecurringRule, Task, TriageItem
from ..schemas import (
    ColumnOut,
    IdeaOut,
    JobOut,
    ProjectOut,
    RecurringOut,
    TaskOut,
    TriageOut,
)
from .common import local_to_utc, local_today
from .items import project_columns
from .recurrence import due_rules, missed_count
from .tags import get_colors

OUT = {
    "projects": ProjectOut,
    "columns": ColumnOut,
    "tasks": TaskOut,
    "jobs": JobOut,
    "recurring": RecurringOut,
    "ideas": IdeaOut,
    "triage": TriageOut,
}

_PRIO = {"urgent": 0, "high": 1, "normal": 2, "low": 3}


def dump(obj) -> dict[str, Any]:
    for name, model in ENTITIES.items():
        if isinstance(obj, model):
            return OUT[name].model_validate(obj).model_dump(mode="json")
    raise TypeError(type(obj))


def _live(model):
    return select(model).where(model.deleted_at.is_(None))


def portfolio(db: Session) -> dict[str, Any]:
    today = local_today()
    life = list(
        db.scalars(
            _live(Task).where(Task.project_id.is_(None), Task.domain == "life", Task.status != "done")
        )
    )
    life.sort(key=lambda t: (t.due_at or datetime.max, _PRIO.get(t.priority, 2), t.position))
    recurring = list(db.scalars(_live(RecurringRule).where(RecurringRule.active.is_(True))))
    recurring.sort(key=lambda r: r.next_due)

    projects = list(db.scalars(_live(Project)))
    projects.sort(key=lambda p: (p.status != "active", _PRIO.get(p.priority, 2), p.position, p.id))
    open_counts: dict[int, dict[str, int]] = {}
    for t in db.scalars(_live(Task).where(Task.project_id.is_not(None))):
        c = open_counts.setdefault(t.project_id, {"open": 0, "done": 0})
        c["done" if t.status == "done" else "open"] += 1

    jobs = list(db.scalars(_live(Job)))
    jobs.sort(key=lambda j: (j.stage == "closed", _PRIO.get(j.priority, 2), j.position, j.id))
    job_tasks = list(
        db.scalars(_live(Task).where(Task.domain == "job", Task.status != "done", Task.project_id.is_(None)))
    )
    return {
        "today": today.isoformat(),
        "life": {
            "tasks": [dump(t) for t in life],
            "recurring": [dump(r) | {"due": r.next_due <= today} for r in recurring],
        },
        "projects": [dump(p) | {"counts": open_counts.get(p.id, {"open": 0, "done": 0})} for p in projects],
        "jobs": {"jobs": [dump(j) for j in jobs], "tasks": [dump(t) for t in job_tasks]},
    }


def today_queue(db: Session, today: date | None = None) -> dict[str, Any]:
    today = today or local_today()
    end = datetime.combine(today + timedelta(days=1), time(0, 0))
    start = datetime.combine(today, time(0, 0))
    open_q = _live(Task).where(Task.status != "done").where(
        or_(
            # undated life chores live in the queue until done
            (Task.project_id.is_(None)) & (Task.domain == "life") & (Task.due_at.is_(None)),
            # anything dated today or overdue
            Task.due_at < end,
        )
    )
    tasks = list(db.scalars(open_q))
    tasks.sort(key=lambda t: (t.due_at is None, t.due_at or datetime.max, _PRIO.get(t.priority, 2), t.position))
    start_utc = local_to_utc(start)
    done_today = list(db.scalars(_live(Task).where(Task.status == "done", Task.completed_at >= start_utc)))
    jobs_due = list(db.scalars(_live(Job).where(Job.stage != "closed", Job.next_action_at < end)))
    prompts = [
        dump(r) | {"missed": missed_count(r, today)} for r in due_rules(db, today)
    ]
    return {
        "today": today.isoformat(),
        "tasks": [dump(t) | {"overdue": bool(t.due_at and t.due_at < start)} for t in tasks],
        "recurring_due": prompts,
        "jobs_due": [dump(j) for j in jobs_due],
        "done_today": [dump(t) for t in done_today],
    }


def project_board(db: Session, project: Project) -> dict[str, Any]:
    cols = project_columns(db, project.id)
    tasks = list(db.scalars(_live(Task).where(Task.project_id == project.id).order_by(Task.position, Task.id)))
    ideas = list(db.scalars(_live(Idea).where(Idea.project_id == project.id).order_by(Idea.id.desc())))
    return {
        "project": dump(project),
        "columns": [dump(c) for c in cols],
        "tasks": [dump(t) for t in tasks],
        "ideas": [dump(i) for i in ideas],
    }


def project_context_markdown(board: dict[str, Any]) -> str:
    """A compact markdown brief for Claude Code."""
    p = board["project"]
    lines = [f"# Project: {p['name']}  (id {p['id']}, {p['status']}, priority {p['priority']})"]
    if p["next_action"]:
        lines.append(f"Next action: {p['next_action']}")
    if p["tags"]:
        lines.append("Tags: " + " ".join(f"#{t}" for t in p["tags"]))
    if p["url"]:
        lines.append(f"URL: {p['url']}")
    if p["github_repo"]:
        lines.append(f"GitHub: {p['github_repo']}")
    if p["description_md"]:
        lines += ["", p["description_md"].strip()]
    for col in board["columns"]:
        tasks = [t for t in board["tasks"] if t["column_id"] == col["id"]]
        lines += ["", f"## {col['name']} ({len(tasks)})"]
        for t in tasks:
            meta = [f"#{t['id']}", t["priority"]] + [f"#{x}" for x in t["tags"]]
            lines.append(f"- {t['title']}  [{' '.join(meta)}]")
            for item in t.get("checklist") or []:
                lines.append(f"  - [{'x' if item.get('done') else ' '}] {item.get('text', '')}")
            if t["description_md"]:
                desc = t["description_md"].strip().replace("\n", "\n  ")
                lines.append(f"  {desc[:1500]}")
    open_ideas = [i for i in board["ideas"] if i["status"] == "open"]
    if open_ideas:
        lines += ["", f"## Ideas / Notes ({len(open_ideas)})"]
        for i in open_ideas:
            lines.append(f"- (idea {i['id']}) " + i["body_md"].strip().replace("\n", "\n  ")[:2000])
    return "\n".join(lines)


def find_project(db: Session, ref: str | int) -> Project | None:
    if isinstance(ref, int) or str(ref).isdigit():
        p = db.get(Project, int(ref))
        return p if p and p.deleted_at is None else None
    needle = str(ref).strip().lower()
    projects = list(db.scalars(_live(Project)))
    for p in projects:
        if p.name.lower() == needle:
            return p
    matches = [p for p in projects if needle in p.name.lower()]
    return matches[0] if len(matches) == 1 else None


def search(db: Session, query: str, limit: int = 50) -> dict[str, list[dict[str, Any]]]:
    """Newest changes first. "#tag" finds rows with exactly that tag; anything else is a text search."""
    query = query.strip()
    tag = query[1:].lower() if query.startswith("#") and not re.search(r"\s", query) else ""
    fields = {
        "projects": (Project.name, Project.description_md, Project.next_action),
        "tasks": (Task.title, Task.description_md),
        "jobs": (Job.company, Job.role, Job.notes_md, Job.next_action),
        "ideas": (Idea.body_md,),
    }
    out: dict[str, list[dict[str, Any]]] = {}
    for name, columns in fields.items():
        model = ENTITIES[name]
        q = _live(model).order_by(model.rev.desc(), model.id.desc())
        if not query:
            rows = []
        elif tag:
            rows = [r for r in db.scalars(q) if any(t.lower().lstrip("#") == tag for t in r.tags or [])][:limit]
        else:
            rows = db.scalars(q.where(or_(*(c.icontains(query, autoescape=True) for c in columns))).limit(limit))
        out[name] = [dump(r) for r in rows]
    return out


def sync_since(db: Session, since: int) -> dict[str, Any]:
    from sqlalchemy import text

    row = db.execute(text("SELECT value FROM meta WHERE key = 'rev'")).first()
    out: dict[str, Any] = {"rev": int(row[0]) if row else 0, "since": since}
    for name, model in ENTITIES.items():
        rows = db.scalars(select(model).where(model.rev > since).order_by(model.rev))
        if since == 0:
            rows = (r for r in rows if r.deleted_at is None)
        out[name] = [dump(r) for r in rows]
    out["tag_colors"] = get_colors(db)
    return out


__all__ = [
    "BoardColumn",
    "TriageItem",
    "dump",
    "find_project",
    "portfolio",
    "project_board",
    "project_context_markdown",
    "search",
    "sync_since",
    "today_queue",
]
