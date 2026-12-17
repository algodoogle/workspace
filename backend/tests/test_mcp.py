import asyncio
import json

import pytest


def run(coro):
    return asyncio.run(coro)


def _payload(result):
    if getattr(result, "structured_content", None):
        sc = result.structured_content
        return sc.get("result", sc) if isinstance(sc, dict) else sc
    text = result.content[0].text
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


async def _call(name, args=None):
    from mcp import Client

    from app.mcp_server import mcp

    async with Client(mcp) as c:
        return await c.call_tool(name, args or {})


def _seed(session):
    from app.services.items import create_project, create_task

    p = create_project(session, {"name": "Discord bot", "description_md": "Python bot"})
    create_task(session, {"title": "Add /remind command", "project_id": p.id, "description_md": "```python\nasync def remind(): ...\n```"})
    session.commit()
    return p


def test_read_tools(session):
    p = _seed(session)
    projects = _payload(run(_call("list_projects")))
    assert projects[0]["name"] == "Discord bot"
    ctx = _payload(run(_call("get_project_context", {"project": "discord"})))
    assert "Add /remind command" in ctx and "## TODO" in ctx
    ctx2 = _payload(run(_call("get_project_context", {"project": str(p.id)})))
    assert "Discord bot" in ctx2


def test_propose_task_goes_to_triage(session):
    from app.models import Task, TriageItem

    _seed(session)
    res = _payload(run(_call("propose_task", {"title": "Write tests", "project": "Discord bot"})))
    assert res["staged"] is True
    session.expire_all()
    assert session.query(TriageItem).filter_by(status="pending").count() == 1
    assert session.query(Task).count() == 1  # board unchanged


def test_add_task_staged_when_direct_writes_off(session, monkeypatch):
    from app.models import Task

    _seed(session)
    res = _payload(run(_call("add_task", {"title": "Deploy", "project": "Discord bot"})))
    assert res["staged"] is True
    session.expire_all()
    assert session.query(Task).count() == 1


def test_add_task_direct_when_enabled(session, monkeypatch):
    from app.config import get_settings
    from app.models import Task

    _seed(session)
    monkeypatch.setattr(get_settings(), "mcp_direct_writes", True)
    res = _payload(run(_call("add_task", {"title": "Deploy", "project": "Discord bot", "column": "In Progress"})))
    assert res["added"] is True and res["task"]["origin"] == "claude" and res["task"]["status"] == "in_progress"
    session.expire_all()
    assert session.query(Task).count() == 2


def _err(result):
    assert result.is_error, result
    return result.content[0].text


@pytest.fixture()
def writes(monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "mcp_direct_writes", True)


def _email(session, subject, body="Hello", kind="life_task", payload=None, ref=None):
    from app.services import triage

    item = triage.stage(
        session, source="email", source_ref=ref or subject, proposed_type=kind,
        payload=payload or {"title": f"Deal with {subject}", "description_md": "x", "domain": "life", "priority": "normal"},
        reason="test", snippet=f"Sam <sam@example.com>\n{subject}\n\n{body}",
    )
    session.commit()
    return item


def test_direct_writes_refused_when_off(session):
    from app.models import Task

    _seed(session)
    task_id = session.query(Task).first().id
    item = _email(session, "Rent")
    for name, args in [("remove_task", {"task_id": task_id}), ("update_task", {"task_id": task_id, "title": "x"}),
                       ("approve_inbox_item", {"triage_id": item.id}), ("discard_inbox_items", {"triage_ids": [item.id]})]:
        assert "MCP_DIRECT_WRITES" in _err(run(_call(name, args)))
    session.expire_all()
    assert session.query(Task).filter(Task.deleted_at.is_(None)).count() == 1


def test_task_tools(session, writes):
    p = _seed(session)
    life = _payload(run(_call("add_task", {"title": "Buy milk", "due_at": "2026-12-20", "checklist": ["oat", "semi"]})))
    assert life["added"] and life["task"]["domain"] == "life" and life["task"]["project_id"] is None
    assert life["task"]["due_at"].startswith("2026-12-20") and len(life["task"]["checklist"]) == 2
    tid = life["task"]["id"]

    listed = _payload(run(_call("list_tasks", {"domain": "life"})))
    assert [t["title"] for t in listed] == ["Buy milk"] and listed[0]["checklist"] == "0/2"
    board = _payload(run(_call("list_tasks", {"project": "discord"})))
    assert board[0]["column"] == "TODO" and board[0]["project"] == "Discord bot"

    # move onto the board, into a named column, and tick the checklist
    res = _payload(run(_call("update_task", {"task_id": tid, "project": str(p.id), "column": "In Progress",
                                             "checklist": [{"text": "oat", "done": True}], "add_checklist_items": ["soy"],
                                             "due_at": ""})))
    t = res["task"]
    assert t["project_id"] == p.id and t["status"] == "in_progress" and t["due_at"] is None
    assert [c["text"] for c in t["checklist"]] == ["oat", "soy"]
    full = _payload(run(_call("get_task", {"task_id": tid})))
    assert full["column"] == "In Progress"

    assert "No column" in _err(run(_call("update_task", {"task_id": tid, "column": "Nope"})))
    assert "due_at" in _err(run(_call("add_task", {"title": "x", "due_at": "next tuesday"})))

    # off the board again, then remove
    t = _payload(run(_call("update_task", {"task_id": tid, "project": "none"})))["task"]
    assert t["project_id"] is None and t["column_id"] is None and t["domain"] == "life"
    assert _payload(run(_call("remove_task", {"task_id": tid})))["removed"]
    assert _payload(run(_call("list_tasks", {"domain": "life"}))) == []
    assert "not found" in _err(run(_call("get_task", {"task_id": tid})))


def test_inbox_sorting(session, writes):
    from app.models import Job, Task

    p = _seed(session)
    rent = _email(session, "Rent due", body="Pay rent by Friday " * 100)
    promo = _email(session, "Sale!", ref="promo")
    alert = _email(session, "Indeed alert", ref="indeed")
    applied = _email(session, "Application received", ref="app", kind="job",
                     payload={"company": "Acme", "role": "Data Analyst", "stage": "applied", "notes_md": "", "tags": []})

    inbox = _payload(run(_call("list_inbox")))
    assert {i["subject"] for i in inbox} == {"Rent due", "Sale!", "Indeed alert", "Application received"}
    item = next(i for i in inbox if i["subject"] == "Rent due")
    assert item["from"] == "Sam <sam@example.com>" and len(item["body"]) == 400
    assert len(_payload(run(_call("get_inbox_item", {"triage_id": rent.id})))["body"]) > 400

    res = _payload(run(_call("approve_inbox_item", {"triage_id": rent.id, "title": "Pay rent", "priority": "high",
                                                     "due_at": "2026-12-19"})))
    assert res["created_type"] == "task" and res["created"]["title"] == "Pay rent"
    assert res["created"]["origin"] == "inbox" and res["created"]["priority"] == "high"

    # file an email onto a project board, in a chosen column
    res = _payload(run(_call("approve_inbox_item", {"triage_id": alert.id, "project": "discord", "column": "On Hold"})))
    assert res["created"]["project_id"] == p.id and res["created"]["status"] == "on_hold"

    assert _payload(run(_call("approve_inbox_item", {"triage_id": applied.id})))["created_type"] == "job"
    res = _payload(run(_call("discard_inbox_items", {"triage_ids": [promo.id, rent.id, 9999]})))
    assert res["discarded"] == [promo.id]
    assert set(res["skipped"]) == {str(rent.id), "9999"} or set(res["skipped"]) == {rent.id, 9999}
    assert "already approved" in _err(run(_call("approve_inbox_item", {"triage_id": rent.id})))

    assert _payload(run(_call("list_inbox"))) == []
    session.expire_all()
    assert session.query(Task).count() == 3 and session.query(Job).count() == 1


def test_approve_can_change_type(session, writes):
    from app.models import Idea

    item = _email(session, "Thoughts")
    res = _payload(run(_call("approve_inbox_item", {"triage_id": item.id, "type": "idea"})))
    assert res["created_type"] == "idea"
    session.expire_all()
    assert "Deal with Thoughts" in session.query(Idea).one().body_md


def test_refresh_inbox(session, monkeypatch):
    from app.mail import scan

    assert "not connected" in _err(run(_call("refresh_inbox")))
    seen = {}

    def fake(db, unread=False):
        seen["unread"] = unread
        return {"scanned": 3, "staged": 2, "requests": ["GET ..."]}

    monkeypatch.setattr(scan, "scan_inbox", fake)
    res = _payload(run(_call("refresh_inbox", {"unread_only": True})))
    assert seen["unread"] is True and res["staged"] == 2 and "requests" not in res and res["pending"] == 0
    assert _payload(run(_call("inbox_status")))["configured"] is False


def test_mcp_http_requires_bearer(client):
    r = client.post("/mcp", json={}, headers={"Authorization": ""})
    assert r.status_code == 401


@pytest.mark.parametrize("path", ["/mcp"])
def test_mcp_http_initialize(client, path):
    r = client.post(
        path,
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize",
              "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}},
        headers={"Accept": "application/json, text/event-stream"},
    )
    assert r.status_code == 200, r.text
    assert "workspace" in r.text
