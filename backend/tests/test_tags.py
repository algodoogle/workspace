def _sync(client, since=0):
    return client.get(f"/api/sync?since={since}").json()


def test_rename_updates_every_row_and_merges_duplicates(client):
    p = client.post("/api/projects", json={"name": "Site", "tags": ["web"]}).json()
    a = client.post("/api/tasks", json={"title": "a", "tags": ["Web", "bug"]}).json()
    b = client.post("/api/tasks", json={"title": "b", "tags": ["web", "site"]}).json()
    c = client.post("/api/tasks", json={"title": "c", "tags": ["website"]}).json()
    i = client.post("/api/ideas", json={"body_md": "try #web, not #web-dev", "tags": ["web", "web-dev"]}).json()
    tr = client.post("/api/triage", json={"proposed_type": "life_task", "payload": {"title": "x", "tags": ["web"]}}).json()
    rev = _sync(client)["rev"]

    r = client.post("/api/tags/rename", json={"name": "web", "new_name": "#Site"})
    assert r.status_code == 200 and r.json() == {"changed": 5}

    got = _sync(client, rev)
    assert got["rev"] > rev
    assert {t["id"]: t["tags"] for t in got["tasks"]} == {a["id"]: ["site", "bug"], b["id"]: ["site"]}
    assert got["projects"][0]["id"] == p["id"] and got["projects"][0]["tags"] == ["site"]
    assert got["ideas"][0]["id"] == i["id"] and got["ideas"][0]["body_md"] == "try #site, not #web-dev"
    assert got["triage"][0]["id"] == tr["id"] and got["triage"][0]["payload"]["tags"] == ["site"]
    assert client.get(f"/api/tasks/{c['id']}").json()["tags"] == ["website"]


def test_delete_tag_keeps_the_tasks(client):
    t = client.post("/api/tasks", json={"title": "shop", "tags": ["errand", "home"]}).json()
    client.post("/api/tags/color", json={"name": "errand", "color": "pink"})
    assert client.post("/api/tags/delete", json={"name": "errand"}).json() == {"changed": 1}
    after = client.get(f"/api/tasks/{t['id']}").json()
    assert after["title"] == "shop" and after["tags"] == ["home"] and after["deleted_at"] is None
    assert _sync(client)["tag_colors"] == {}


def test_colors_sync_and_follow_a_rename(client):
    rev = _sync(client)["rev"]
    assert client.post("/api/tags/color", json={"name": "Bug", "color": "#FF00AA"}).status_code == 200
    got = _sync(client, rev)
    assert got["rev"] > rev and got["tag_colors"] == {"bug": "#ff00aa"}
    client.post("/api/tags/rename", json={"name": "bug", "new_name": "defect"})
    assert _sync(client)["tag_colors"] == {"defect": "#ff00aa"}
    client.post("/api/tags/color", json={"name": "defect", "color": ""})
    assert _sync(client)["tag_colors"] == {}


def test_bad_tag_input_is_refused(client):
    for new in ("", "two words", "a,b", "x" * 41):
        assert client.post("/api/tags/rename", json={"name": "a", "new_name": new}).status_code == 422
    assert client.post("/api/tags/color", json={"name": "a", "color": "red;x"}).status_code == 422
    assert client.post("/api/tags/delete", json={"name": "a"}, headers={"Authorization": ""}).status_code == 401
