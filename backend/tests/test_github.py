import json

import pytest

from app.services import github
from app.services.common import Invalid


class FakeGitHub:
    """Answers the GET requests the app makes, from memory."""

    def __init__(self):
        self.issues = [
            {"number": 1, "title": "First", "body": "Steps\r\nhere", "html_url": "https://github.com/Me/App/issues/1"},
            {"number": 2, "title": "A PR", "body": None, "html_url": "x", "pull_request": {}},
            {"number": 3, "title": "Third", "body": None, "html_url": "https://github.com/Me/App/issues/3"},
        ]
        self.readme = "# App\n[docs](docs/a.md) ![logo](./logo.png)"
        self.calls = []
        self.fail = None
        self.issues_off = False

    def __call__(self, url, headers):
        self.calls.append((url, headers))
        if self.fail:
            return self.fail
        path, _, query = url.removeprefix(github.API).partition("?")
        if path.lower() == "/repos/me/app":
            return 200, {}, json.dumps({"full_name": "Me/App", "name": "App", "default_branch": "main",
                                        "html_url": "https://github.com/Me/App", "description": "An app"}).encode()
        if path == "/repos/Me/App/readme":
            return (200, {}, self.readme.encode()) if self.readme else (404, {}, b"{}")
        if path == "/repos/Me/App/issues":
            if self.issues_off:
                return 410, {}, b"{}"
            page = int(query.rsplit("page=", 1)[1])
            return 200, {}, json.dumps(self.issues[(page - 1) * github.PAGE: page * github.PAGE]).encode()
        return 404, {}, b"{}"


@pytest.fixture()
def gh(monkeypatch):
    fake = FakeGitHub()
    monkeypatch.setattr(github, "_http", fake)
    return fake


def cards(client, project_id):
    return client.get("/api/tasks", params={"project_id": project_id}).json()


def do_import(client, **body):
    return client.post("/api/github/import", json={"repo": "https://github.com/me/app", **body})


@pytest.mark.parametrize("link", [
    "Me/App", "https://github.com/Me/App", "http://www.github.com/Me/App/", "github.com/Me/App/issues?q=1",
    "git@github.com:Me/App.git", "https://github.com/Me/App.git", "ssh://git@github.com/Me/App.git", " Me/App ",
])
def test_parse_repo(link):
    assert github.parse_repo(link) == "Me/App"


@pytest.mark.parametrize("link", ["", "App", "https://gitlab.com/Me/App", "https://evil.com/github.com/Me/App", "Me/..", "a b/c"])
def test_parse_repo_rejects(link):
    with pytest.raises(Invalid):
        github.parse_repo(link)


def test_import_sets_up_project(client, gh):
    res = do_import(client)
    assert res.status_code == 201, res.text
    p = res.json()["project"]
    assert (p["name"], p["github_repo"], p["url"]) == ("App", "Me/App", "https://github.com/Me/App")
    assert "https://github.com/Me/App/blob/main/docs/a.md" in p["description_md"]
    assert "https://raw.githubusercontent.com/Me/App/main/logo.png" in p["description_md"]
    tasks = cards(client, p["id"])
    assert [t["title"] for t in tasks] == ["First", "Third"]  # no pull request
    assert tasks[0]["description_md"] == "Steps\nhere"
    assert tasks[0]["url"].endswith("/issues/1")
    assert {t["status"] for t in tasks} == {"todo"} and all(t["column_id"] for t in tasks)
    assert "GitHub: Me/App" in client.get(f"/api/projects/{p['id']}/context").text


def test_import_twice_is_refused_but_allowed_after_delete(client, gh):
    p = do_import(client, name="Mine").json()["project"]
    assert p["name"] == "Mine"
    again = do_import(client)
    assert again.status_code == 422 and "Mine" in again.json()["detail"]
    client.delete(f"/api/projects/{p['id']}")
    assert do_import(client).json()["added"] == 2


def test_import_without_readme_or_issues(client, gh):
    gh.readme = ""
    gh.issues_off = True
    res = do_import(client).json()
    assert res["project"]["description_md"] == "An app" and res["added"] == 0


def test_failed_import_leaves_nothing(client, gh):
    gh.fail = (404, {}, b"{}")
    res = do_import(client)
    assert res.status_code == 502 and "GITHUB_TOKEN" in res.json()["detail"]
    assert client.get("/api/projects").json() == []


def test_sync_adds_only_new_issues(client, gh):
    pid = do_import(client).json()["project"]["id"]
    removed = cards(client, pid)[0]
    client.delete(f"/api/tasks/{removed['id']}")
    moved = cards(client, pid)[0]
    client.patch(f"/api/tasks/{moved['id']}", json={"project_id": None})
    gh.issues.append({"number": 4, "title": "New", "body": "", "html_url": ""})
    res = client.post(f"/api/projects/{pid}/github/sync").json()
    assert res["added"] == 1 and res["checked"]
    assert [t["title"] for t in cards(client, pid)] == ["New"]
    assert client.post(f"/api/projects/{pid}/github/sync").json()["added"] == 0


def test_auto_sync_is_throttled_and_optional(client, gh):
    p = client.post("/api/projects", json={"name": "X", "github_repo": "https://github.com/Me/App.git"}).json()
    assert p["github_repo"] == "Me/App"
    url = f"/api/projects/{p['id']}/github/sync?auto=true"
    assert client.post(url).json()["added"] == 2
    n = len(gh.calls)
    assert client.post(url).json()["checked"] is False
    assert len(gh.calls) == n
    other = client.post("/api/projects", json={"name": "Y", "github_repo": "Me/App", "github_sync": False}).json()
    assert client.post(f"/api/projects/{other['id']}/github/sync?auto=true").json()["checked"] is False
    assert client.post(f"/api/projects/{other['id']}/github/sync").json()["added"] == 2  # its own cards


def test_sync_reports_a_missing_repository(client, gh):
    p = client.post("/api/projects", json={"name": "X", "github_repo": "Me/Gone"}).json()
    res = client.post(f"/api/projects/{p['id']}/github/sync")
    assert res.status_code == 502 and "not found" in res.json()["detail"]


def test_settings_validate_and_clear_the_link(client, gh):
    p = client.post("/api/projects", json={"name": "X"}).json()
    bad = client.patch(f"/api/projects/{p['id']}", json={"github_repo": "https://example.com/a"})
    assert bad.status_code == 422
    assert client.post(f"/api/projects/{p['id']}/github/sync").status_code == 422
    client.patch(f"/api/projects/{p['id']}", json={"github_repo": "Me/App"})
    cleared = client.patch(f"/api/projects/{p['id']}", json={"github_repo": ""}).json()
    assert cleared["github_repo"] == ""


def test_pages_and_rate_limit(client, gh):
    gh.issues = [{"number": n, "title": f"i{n}", "body": "", "html_url": ""} for n in range(1, 151)]
    assert do_import(client).json()["added"] == 150
    gh.fail = (403, {"x-ratelimit-remaining": "0"}, b"{}")
    p = client.get("/api/projects").json()[0]
    res = client.post(f"/api/projects/{p['id']}/github/sync")
    assert res.status_code == 502 and "limit" in res.json()["detail"]


def test_token_is_sent_only_when_set(client, gh, monkeypatch):
    from app.config import get_settings

    do_import(client)
    assert all("Authorization" not in h for _, h in gh.calls)
    monkeypatch.setattr(get_settings(), "github_token", "t0k")
    github.fetch_repo("Me/App")
    assert gh.calls[-1][1]["Authorization"] == "Bearer t0k"


def test_absolute_links_leaves_code_and_full_urls():
    src = "[a](#x) [b](https://e.com) [![i](i.png)](docs)\n```\n[c](d.md)\n```\n<img src=\"p.png\">"
    out = github.absolute_links(src, "o/r", "main")
    assert "[a](#x)" in out and "[b](https://e.com)" in out and "[c](d.md)" in out
    assert "[![i](https://raw.githubusercontent.com/o/r/main/i.png)](https://github.com/o/r/blob/main/docs)" in out
    assert 'src="https://raw.githubusercontent.com/o/r/main/p.png"' in out


def test_checkbox_lines_become_subtasks(client, gh):
    gh.issues = [{"number": 1, "title": "Ship", "html_url": "",
                  "body": "Intro\r\n\r\n- [ ] Build it\r\n  - [x] Plan it\r\n- [ ]\r\nText below\r\n\r\nOutro"}]
    pid = do_import(client).json()["project"]["id"]
    card = cards(client, pid)[0]
    assert card["checklist"] == [
        {"text": "Build it", "done": False}, {"text": "Plan it", "done": True}, {"text": "Text below", "done": False},
    ]
    assert card["description_md"] == "Intro\n\nOutro"
    assert card["status"] == "todo"


def test_split_checklist_edge_cases():
    code = "```\n- [ ] sample\n```"
    assert github.split_checklist(code) == (code, [])
    assert github.split_checklist("- [ ]\n- [ ] b") == ("", [{"text": "b", "done": False}])
    assert github.split_checklist("- [link](x)\n- plain")[1] == []
    long = "x" * 400
    rest, items = github.split_checklist(f"- [ ] {long}")
    assert rest == long and len(items[0]["text"]) == 300
