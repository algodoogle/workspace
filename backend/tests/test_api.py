from datetime import date, timedelta


def test_auth_required(client):
    r = client.get("/api/portfolio", headers={"Authorization": ""})
    assert r.status_code == 401
    assert client.get("/healthz").status_code == 200


def test_cookie_login(client):
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as anon:
        assert anon.get("/api/auth/me").status_code == 401
        assert anon.post("/api/auth/login", json={"token": "wrong"}).status_code == 401
        assert anon.post("/api/auth/login", json={"token": "test-token"}).status_code == 200
        assert anon.get("/api/auth/me").status_code == 200


def test_project_default_columns_and_board(client):
    p = client.post("/api/projects", json={"name": "Factorio mod", "tags": ["lua"]}).json()
    board = client.get(f"/api/projects/{p['id']}/board").json()
    assert [c["name"] for c in board["columns"]] == ["TODO", "In Progress", "On Hold", "Done"]
    assert board["columns"][-1]["is_done"] is True


def test_task_move_sets_status_and_completion(client):
    p = client.post("/api/projects", json={"name": "VR game"}).json()
    cols = client.get(f"/api/projects/{p['id']}/board").json()["columns"]
    t = client.post("/api/tasks", json={"title": "Set up Godot XR", "project_id": p["id"]}).json()
    assert t["column_id"] == cols[0]["id"] and t["status"] == "todo" and t["domain"] == "project"

    moved = client.post(f"/api/tasks/{t['id']}/move", json={"column_id": cols[3]["id"], "position": 1}).json()
    assert moved["status"] == "done" and moved["completed_at"]

    back = client.patch(f"/api/tasks/{t['id']}", json={"status": "in_progress"}).json()
    assert back["column_id"] == cols[1]["id"] and back["completed_at"] is None


def test_checklist_all_ticked_moves_card_to_done(client):
    p = client.post("/api/projects", json={"name": "Portfolio site"}).json()
    cols = client.get(f"/api/projects/{p['id']}/board").json()["columns"]
    t = client.post("/api/tasks", json={"title": "Case studies", "project_id": p["id"],
                                        "checklist": [{"text": "VR game"}, {"text": "Bot"}]}).json()
    assert t["checklist"] == [{"text": "VR game", "done": False}, {"text": "Bot", "done": False}]

    half = client.patch(f"/api/tasks/{t['id']}", json={"checklist": [{"text": "VR game", "done": True}, {"text": "Bot", "done": False}]}).json()
    assert half["status"] == "todo" and half["column_id"] == cols[0]["id"]

    done = client.patch(f"/api/tasks/{t['id']}", json={"checklist": [{"text": "VR game", "done": True}, {"text": "Bot", "done": True}]}).json()
    assert done["status"] == "done" and done["column_id"] == cols[3]["id"] and done["completed_at"]
    assert "[x] Bot" in client.get(f"/api/projects/{p['id']}/context").text


def test_version_conflict_returns_current(client):
    t = client.post("/api/tasks", json={"title": "Do the laundry"}).json()
    ok = client.patch(f"/api/tasks/{t['id']}", json={"title": "Laundry", "version": t["version"]})
    assert ok.status_code == 200
    stale = client.patch(f"/api/tasks/{t['id']}", json={"title": "Old", "version": t["version"]})
    assert stale.status_code == 409
    assert stale.json()["current"]["title"] == "Laundry"


def test_today_queue(client):
    client.post("/api/tasks", json={"title": "Go to shops", "tags": ["errand"]})
    client.post("/api/tasks", json={"title": "Dentist", "due_at": f"{date.today() + timedelta(days=5)}T10:00:00"})
    client.post("/api/tasks", json={"title": "Overdue form", "due_at": f"{date.today() - timedelta(days=2)}T09:00:00"})
    today = client.get("/api/today").json()
    titles = [t["title"] for t in today["tasks"]]
    assert "Go to shops" in titles and "Overdue form" in titles and "Dentist" not in titles
    assert next(t for t in today["tasks"] if t["title"] == "Overdue form")["overdue"]


def test_recurring_flow(client):
    start = date.today() - timedelta(days=1)
    r = client.post("/api/recurring", json={"title": "Pay rent", "freq": "monthly", "anchor_date": str(start)}).json()
    assert r["next_due"] == str(start)
    due = client.get("/api/today").json()["recurring_due"]
    assert [x["title"] for x in due] == ["Pay rent"]
    # Nothing was created on its own:
    assert client.get("/api/tasks").json() == []

    res = client.post(f"/api/recurring/{r['id']}/add").json()
    assert res["task"]["title"] == "Pay rent" and res["task"]["recurrence_id"] == r["id"]
    assert date.fromisoformat(res["rule"]["next_due"]) > date.today()
    assert client.get("/api/today").json()["recurring_due"] == []


def test_promote_idea(client):
    p = client.post("/api/projects", json={"name": "Portfolio site"}).json()
    idea = client.post("/api/ideas", json={"body_md": "# Dark mode toggle\nuse CSS vars", "project_id": p["id"]}).json()
    res = client.post(f"/api/ideas/{idea['id']}/promote", json={"target": "project_task"}).json()
    assert res["result"]["title"] == "Dark mode toggle"
    assert res["result"]["project_id"] == p["id"]
    assert res["idea"]["status"] == "promoted" and res["idea"]["promoted_to_id"] == res["result"]["id"]
    again = client.post(f"/api/ideas/{idea['id']}/promote", json={"target": "project_task"})
    assert again.status_code == 422


def test_triage_approve_with_edit_and_discard(client):
    a = client.post("/api/triage", json={"proposed_type": "life_task", "payload": {"title": "Bin day"}}).json()
    res = client.post(f"/api/triage/{a['id']}/approve", json={"payload": {"title": "Put bins out", "tags": ["errand"]}}).json()
    assert res["result"]["title"] == "Put bins out" and res["result"]["origin"] == "claude"
    assert res["triage"]["status"] == "approved"

    b = client.post("/api/triage", json={"source": "email", "source_ref": "<m1>", "proposed_type": "job",
                                         "payload": {"company": "Acme"}}).json()
    assert client.post(f"/api/triage/{b['id']}/discard").json()["status"] == "discarded"
    dup = client.post("/api/triage", json={"source": "email", "source_ref": "<m1>", "proposed_type": "job",
                                           "payload": {"company": "Acme"}})
    assert dup.status_code == 409
    assert client.get("/api/jobs").json() == []


def test_sync_cursor_and_soft_delete(client):
    first = client.get("/api/sync?since=0").json()
    t = client.post("/api/tasks", json={"title": "Unpack boxes"}).json()
    delta = client.get(f"/api/sync?since={first['rev']}").json()
    assert [x["id"] for x in delta["tasks"]] == [t["id"]]
    client.delete(f"/api/tasks/{t['id']}")
    delta2 = client.get(f"/api/sync?since={delta['rev']}").json()
    assert delta2["tasks"][0]["deleted_at"] is not None
    assert client.get("/api/tasks").json() == []


def test_portfolio_domains(client):
    client.post("/api/tasks", json={"title": "Laundry"})
    client.post("/api/projects", json={"name": "Discord bot"})
    client.post("/api/jobs", json={"company": "Acme", "role": "Backend dev", "stage": "applied"})
    p = client.get("/api/portfolio").json()
    assert [t["title"] for t in p["life"]["tasks"]] == ["Laundry"]
    assert p["projects"][0]["name"] == "Discord bot"
    assert p["jobs"]["jobs"][0]["stage"] == "applied"
