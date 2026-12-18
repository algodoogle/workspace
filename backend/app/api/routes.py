import asyncio
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from sse_starlette.sse import EventSourceResponse

from .. import schemas as s
from ..auth import COOKIE, require_auth, session_cookie_value, token_ok
from ..config import get_settings
from ..db import get_db
from ..events import broadcaster
from ..models import BoardColumn, Idea, Job, Project, RecurringRule, Task, TriageItem
from ..services import github, items, promote, recurrence, tags, trash, triage, views
from ..services.common import apply_fields, check_version, get_live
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
    from ..mail import gmail_api

    return {
        "ok": True,
        "imap_configured": st.imap_configured or gmail_api.connected(),
        "mcp_direct_writes": st.mcp_direct_writes,
    }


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


def _clean_repo(data: dict[str, Any]) -> dict[str, Any]:
    if "github_repo" in data:
        link = (data["github_repo"] or "").strip()
        data["github_repo"] = github.parse_repo(link) if link else ""
    return data


def _project_update(db: Session, project: Project, data: dict[str, Any]) -> Project:
    apply_fields(project, _clean_repo(data))
    db.flush()
    return project


api.include_router(
    crud_router(
        "/projects", Project, s.ProjectCreate, s.ProjectUpdate,
        filters=("status",), order_by=(Project.position,),
        creator=lambda db, d: items.create_project(db, _clean_repo(d)), updater=_project_update,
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


@api.get("/deleted")
def get_deleted(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    """Recently deleted rows. POST /api/<entity>/<id>/restore brings one back."""
    return trash.list_deleted(db)


@api.get("/sync")
def sync(since: int = 0, db: Session = Depends(get_db)) -> dict[str, Any]:
    return views.sync_since(db, since)


# --- GitHub (read-only, on demand) ----------------------------------------------------------
@api.post("/github/import", status_code=201)
def github_import(body: s.GithubImport, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Make a project from a repository: README as its About page, open issues as TODO cards."""
    try:
        project, added = github.import_project(db, body.repo, body.name)
    except github.GitHubError as e:
        raise HTTPException(502, str(e)) from e
    db.commit()
    return {"project": views.dump(project), "added": added}


@api.post("/projects/{project_id}/github/sync")
def github_sync(project_id: int, auto: bool = False, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Add open issues that have no card yet. ?auto=true (opening the page) respects the
    project's setting and skips if it ran in the last few minutes."""
    try:
        result = github.sync_project(db, get_live(db, Project, project_id), auto=auto)
    except github.GitHubError as e:
        raise HTTPException(502, str(e)) from e
    db.commit()
    return result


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


# --- tags (workspace-wide) ------------------------------------------------------------------
@api.post("/tags/rename")
def rename_tag(body: s.TagRename, db: Session = Depends(get_db)) -> dict[str, int]:
    changed = tags.rename_tag(db, body.name, body.new_name)
    db.commit()
    return {"changed": changed}


@api.post("/tags/delete")
def delete_tag(body: s.TagRef, db: Session = Depends(get_db)) -> dict[str, int]:
    """Take the tag off everything that has it. The tasks themselves stay."""
    changed = tags.delete_tag(db, body.name)
    db.commit()
    return {"changed": changed}


@api.post("/tags/color")
def color_tag(body: s.TagColor, db: Session = Depends(get_db)) -> dict[str, bool]:
    tags.set_color(db, body.name, body.color)
    db.commit()
    return {"ok": True}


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
def inbox_scan(unread: bool = False, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Check for new mail, or with ?unread=true recheck every unread inbox message."""
    from ..mail.scan import ScanError, scan_inbox

    try:
        return scan_inbox(db, unread=unread)
    except ScanError as e:
        raise HTTPException(400, str(e)) from e


# --- Gmail OAuth (read-only scope) ------------------------------------------------------------
def _redirect_uri(request: Request) -> str:
    st = get_settings()
    return st.gmail_redirect_uri or str(request.base_url).rstrip("/") + "/api/gmail/callback"


@api.get("/gmail/connect")
def gmail_connect(request: Request) -> RedirectResponse:
    """Start the Google sign-in. Opened by the Connect Gmail button (needs the login cookie)."""
    from ..mail import gmail_api

    try:
        return RedirectResponse(gmail_api.authorization_url(_redirect_uri(request)), status_code=303)
    except gmail_api.GmailError as e:
        raise HTTPException(400, str(e)) from e


@public.get("/gmail/callback")
def gmail_callback(state: str = "", code: str = "", error: str = "") -> RedirectResponse:
    """Google redirects here. Public because the strict login cookie isn't sent on a
    cross-site redirect; it is protected by the single-use state and PKCE instead."""
    from urllib.parse import quote

    from ..mail import gmail_api

    if error or not code:
        return RedirectResponse(f"/settings?gmail=error&msg={quote(error or 'cancelled')}", status_code=303)
    try:
        gmail_api.finish_authorization(state, code)
    except gmail_api.GmailError as e:
        return RedirectResponse(f"/settings?gmail=error&msg={quote(str(e))}", status_code=303)
    return RedirectResponse("/settings?gmail=connected", status_code=303)


@api.post("/gmail/disconnect")
def gmail_disconnect() -> dict[str, bool]:
    from ..mail import gmail_api

    gmail_api.disconnect()
    return {"ok": True}


# --- system: version and on-demand container update -----------------------------------------
@api.get("/system")
def system_info() -> dict[str, Any]:
    st = get_settings()
    return {"version": st.app_version, "updater_configured": bool(st.updater_url and st.updater_token)}


@api.post("/system/update", status_code=202)
def system_update() -> dict[str, Any]:
    """Ask the updater (Watchtower in HTTP API mode) to pull the latest image and restart.
    The app itself never gets Docker access; it only calls the updater with its token."""
    import urllib.error
    import urllib.request

    st = get_settings()
    if not (st.updater_url and st.updater_token):
        raise HTTPException(400, "Updates aren't set up. Set UPDATER_URL and UPDATER_TOKEN (see README).")
    import http.client

    req = urllib.request.Request(st.updater_url, method="GET", headers={"Authorization": f"Bearer {st.updater_token}"})
    still_running = (TimeoutError, ConnectionResetError, http.client.RemoteDisconnected)
    try:
        # Watchtower answers when the pull is done; the restart may cut this request off.
        urllib.request.urlopen(req, timeout=8).close()
    except urllib.error.HTTPError as e:
        raise HTTPException(502, f"Updater refused the request ({e.code})") from e
    except urllib.error.URLError as e:
        if not isinstance(e.reason, still_running):
            raise HTTPException(502, f"Can't reach the updater at {st.updater_url}: {e.reason}") from e
    except still_running:
        pass  # still pulling, or this container is already restarting
    return {"ok": True, "version": st.app_version}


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
