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


def test_no_delete_tools():
    from mcp import Client

    from app.mcp_server import mcp

    async def names():
        async with Client(mcp) as c:
            return [t.name for t in (await c.list_tools()).tools]

    tools = run(names())
    assert "propose_task" in tools
    assert not any("delete" in t or "remove" in t for t in tools)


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
