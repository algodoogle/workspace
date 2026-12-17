import asyncio
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session
from sse_starlette.sse import EventSourceResponse

from .. import schemas as s
from ..auth import COOKIE, require_auth, session_cookie_value, token_ok
from ..config import get_settings
from ..db import get_db
from ..events import broadcaster
from ..models import BoardColumn, Idea, Job, Project, RecurringRule, Task, TriageItem
from ..services import items, promote, recurrence, triage, views
from ..services.common import check_version, get_live
from .crud import crud_router

public = APIRouter(prefix="/api")
api = APIRouter(prefix="/api", dependencies=[Depends(require_auth)])


# --- auth (public) --------------------------------------------------------------
@public.post("/auth/login")
def login(body: s.LoginRequest, response: Response) -> dict[str, bool]:
    if not token_ok(body.token):
        raise HTTPException(401, "invalid token")
    response.set_cookie(
        COOKIE,
        session_cookie_value(),
        httponly=True,
        samesite="strict",
        secure=get_settings().cookie_secure,
        max_age=60 * 60 * 24 * 365,
    )
    return {"ok": True}


@public.post("/auth/logout")
def logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(COOKIE)
    return {"ok": True}


@api.get("/auth/me")
def me() -> dict[str, Any]:
    st = get_settings()
    return {"ok": True, "imap_configured": st.imap_configured, "mcp_direct_writes": st.mcp_direct_writes}


# --- entity CRUD --------------------------------------------------------------------
def _recurring_create(db: Session, data: dict[str, Any]) -> RecurringRule:
    data["next_due"] = data.get("next_due") or data["anchor_date"]
    rule = RecurringRule(**data)
    db.add(rule)
    db.flush()
    return rule


def _recurring_update(db: Session, rule: RecurringRule, data: dict[str, Any]) -> RecurringRule:
    if "next_due" in data and data["next_due"] is None:
        data.pop("next_due")
    for k, v in data.items():
        setattr(rule, k, v)
    if "anchor_date" in data and "next_due" not in data:
        rule.next_due = rule.anchor_date
    db.flush()
    return rule


api.include_router(
    crud_router(
        "/projects", Project, s.ProjectCreate, s.ProjectUpdate,
        filters=("status",), order_by=(Project.position,),
        creator=lambda db, d: items.create_project(db, d),
    )
)
api.include_router(
    crud_router("/columns", BoardColumn, s.ColumnCreate, s.ColumnUpdate,
                filters=("project_id",), order_by=(BoardColumn.position,))
)
api.include_router(
    crud_router(
        "/tasks", Task, s.TaskCreate, s.TaskUpdate,
        filters=("project_id", "domain", "status", "job_id", "column_id"),
        order_by=(Task.position,),
        creator=items.create_task, updater=items.update_task,
    )
)
api.include_router(
    crud_router("/jobs", Job, s.JobCreate, s.JobUpdate, filters=("stage",),
                order_by=(Job.position,), creator=items.create_job)
)
api.include_router(
    crud_router("/recurring", RecurringRule, s.RecurringCreate, s.RecurringUpdate,
                filters=("active", "domain"), order_by=(RecurringRule.next_due,),
                creator=_recurring_create, updater=_recurring_update)
)
api.include_router(
    crud_router("/ideas", Idea, s.IdeaCreate, s.IdeaUpdate, filters=("project_id", "status"),
                order_by=(Idea.id.desc(),))
)


# --- views ----------------------------------------------------------------------------
@api.get("/portfolio")
def get_portfolio(db: Session = Depends(get_db)) -> dict[str, Any]:
    return views.portfolio(db)


@api.get("/today")
def get_today(db: Session = Depends(get_db)) -> dict[str, Any]:
    return views.today_queue(db)


@api.get("/projects/{project_id}/board")
def get_board(project_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    return views.project_board(db, get_live(db, Project, project_id))


@api.get("/projects/{project_id}/context", response_class=Response)
def get_context(project_id: int, db: Session = Depends(get_db)) -> Response:
    board = views.project_board(db, get_live(db, Project, project_id))
    return Response(views.project_context_markdown(board), media_type="text/markdown; charset=utf-8")


@api.get("/search")
def do_search(q: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    return views.search(db, q)


@api.get("/sync")
def sync(since: int = 0, db: Session = Depends(get_db)) -> dict[str, Any]:
    return views.sync_since(db, since)


# --- actions -----------------------------------------------------------------------------
@api.post("/tasks/{task_id}/move")
def move_task(task_id: int, body: s.TaskMove, db: Session = Depends(get_db)) -> dict[str, Any]:
    task = get_live(db, Task, task_id)
    check_version(task, body.version)
    items.move_task(db, task, body.column_id, body.position)
    db.commit()
    return views.dump(task)


@api.post("/ideas/{idea_id}/promote")
def promote_idea(idea_id: int, body: s.PromoteRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    idea = get_live(db, Idea, idea_id)
    check_version(idea, body.version)
    result = promote.promote_idea(db, idea, body.target, body.title, body.project_id, body.column_id)
    db.commit()
    return {"idea": views.dump(idea), "result": views.dump(result)}


@api.post("/recurring/{rule_id}/{action}")
def recurring_action(rule_id: int, action: str, version: int | None = None, db: Session = Depends(get_db)) -> dict[str, Any]:
    rule = get_live(db, RecurringRule, rule_id)
    check_version(rule, version)
    task = None
    if action == "add":
        task = recurrence.act_add(db, rule)
    elif action == "done":
        recurrence.act_done(db, rule)
    elif action == "skip":
        recurrence.act_skip(db, rule)
    else:
        raise HTTPException(404, "unknown action")
    db.commit()
    return {"rule": views.dump(rule), "task": views.dump(task) if task else None}


# --- triage -------------------------------------------------------------------------------
@api.get("/triage")
def list_triage(status: str = "pending", db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    from sqlalchemy import select

    q = select(TriageItem).where(TriageItem.deleted_at.is_(None))
    if status != "all":
        q = q.where(TriageItem.status == status)
    return [views.dump(t) for t in db.scalars(q.order_by(TriageItem.id.desc()))]


@api.post("/triage", status_code=201)
def create_triage(body: s.TriageCreate, db: Session = Depends(get_db)) -> dict[str, Any]:
    item = triage.stage(db, **body.model_dump())
    if item is None:
        raise HTTPException(409, "already staged")
    db.commit()
    return views.dump(item)


@api.patch("/triage/{item_id}")
def edit_triage(item_id: int, body: s.TriageUpdate, db: Session = Depends(get_db)) -> dict[str, Any]:
    item = get_live(db, TriageItem, item_id)
    data = body.model_dump(exclude_unset=True)
    check_version(item, data.pop("version", None))
    for k, v in data.items():
        if v is not None:
            setattr(item, k, v)
    db.commit()
    return views.dump(item)


@api.post("/triage/{item_id}/approve")
def approve_triage(item_id: int, body: s.TriageApprove, db: Session = Depends(get_db)) -> dict[str, Any]:
    item = get_live(db, TriageItem, item_id)
    check_version(item, body.version)
    result = triage.approve(db, item, body.proposed_type, body.payload)
    db.commit()
    return {"triage": views.dump(item), "result": views.dump(result)}


@api.post("/triage/{item_id}/discard")
def discard_triage(item_id: int, version: int | None = None, db: Session = Depends(get_db)) -> dict[str, Any]:
    item = get_live(db, TriageItem, item_id)
    check_version(item, version)
    triage.discard(db, item)
    db.commit()
    return views.dump(item)


# --- inbox (manual scan only) --------------------------------------------------------------
@api.get("/inbox/status")
def inbox_status(db: Session = Depends(get_db)) -> dict[str, Any]:
    from ..mail.scan import scan_status

    return scan_status(db)


@api.post("/inbox/scan")
def inbox_scan(db: Session = Depends(get_db)) -> dict[str, Any]:
    from ..mail.scan import ScanError, scan_inbox

    try:
        return scan_inbox(db)
    except ScanError as e:
        raise HTTPException(400, str(e)) from e


# --- realtime -------------------------------------------------------------------------------
@api.get("/events")
async def events(request: Request) -> EventSourceResponse:
    q = broadcaster.subscribe()

    async def gen():
        try:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    rev = await asyncio.wait_for(q.get(), timeout=20)
                    yield {"event": "rev", "data": str(rev)}
                except asyncio.TimeoutError:
                    yield {"event": "ping", "data": ""}
        finally:
            broadcaster.unsubscribe(q)

    return EventSourceResponse(gen())
