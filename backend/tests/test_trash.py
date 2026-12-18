def test_delete_list_restore(client):
    t = client.post("/api/tasks", json={"title": "Milk"}).json()
    client.delete(f"/api/tasks/{t['id']}")
    listed = client.get("/api/deleted").json()
    assert [(r["entity"], r["id"], r["title"]) for r in listed] == [("tasks", t["id"], "Milk")]
    rev = client.get("/api/sync").json()["rev"]
    back = client.post(f"/api/tasks/{t['id']}/restore")
    assert back.status_code == 200 and back.json()["deleted_at"] is None
    assert [r["id"] for r in client.get(f"/api/sync?since={rev}").json()["tasks"]] == [t["id"]]
    assert client.get("/api/deleted").json() == []
    assert client.post(f"/api/tasks/{t['id']}/restore").json()["version"] == back.json()["version"]  # no-op


def test_restore_task_needs_its_project(client):
    p = client.post("/api/projects", json={"name": "P"}).json()
    t = client.post("/api/tasks", json={"title": "T", "project_id": p["id"]}).json()
    client.delete(f"/api/tasks/{t['id']}")
    client.delete(f"/api/projects/{p['id']}")
    res = client.post(f"/api/tasks/{t['id']}/restore")
    assert res.status_code == 422 and '"P"' in res.json()["detail"]
    client.post(f"/api/projects/{p['id']}/restore")
    assert client.post(f"/api/tasks/{t['id']}/restore").status_code == 200


def test_restore_task_whose_column_is_gone(client):
    p = client.post("/api/projects", json={"name": "P"}).json()
    col = client.post("/api/columns", json={"project_id": p["id"], "name": "Later", "position": 9}).json()
    t = client.post("/api/tasks", json={"title": "T", "project_id": p["id"], "column_id": col["id"]}).json()
    client.delete(f"/api/tasks/{t['id']}")
    client.delete(f"/api/columns/{col['id']}")
    back = client.post(f"/api/tasks/{t['id']}/restore").json()
    names = {c["id"]: c["name"] for c in client.get("/api/columns", params={"project_id": p["id"]}).json()}
    assert names[back["column_id"]] == "TODO"


def test_every_kind_restores(client):
    bodies = {"jobs": {"company": "Acme"}, "ideas": {"body_md": "# Idea\nmore"},
              "recurring": {"title": "Bins", "anchor_date": "2026-12-18"}}
    for entity, body in bodies.items():
        row = client.post(f"/api/{entity}", json=body).json()
        client.delete(f"/api/{entity}/{row['id']}")
        assert client.post(f"/api/{entity}/{row['id']}/restore").json()["deleted_at"] is None


def test_search_tags_wildcards_and_next_action(client):
    client.post("/api/tasks", json={"title": "100% done", "tags": ["web"]})
    client.post("/api/tasks", json={"title": "other", "tags": ["webby"]})
    client.post("/api/jobs", json={"company": "Acme", "next_action": "Phone Sam"})

    def find(q):
        return client.get("/api/search", params={"q": q}).json()

    assert [t["title"] for t in find("#web")["tasks"]] == ["100% done"]
    assert [t["title"] for t in find("%")["tasks"]] == ["100% done"]
    assert [j["company"] for j in find("phone")["jobs"]] == ["Acme"]
    assert find(" ")["tasks"] == []
