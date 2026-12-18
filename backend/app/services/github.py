"""Read-only GitHub link for projects: import a repository, add its open issues as cards.

Only GET requests to api.github.com are made, and only when a project page is opened or a
button is pressed. Nothing runs on a timer and nothing is written to GitHub. Public
repositories need no setup; GITHUB_TOKEN gives access to private ones.
"""
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import utcnow
from ..models import Meta, Project, Task
from .common import Invalid
from .items import create_project, create_task

API = "https://api.github.com"
PAGE = 100
MAX_PAGES = 20
MAX_TEXT = 200_000
# Opening a project page syncs at most this often. The Sync button always syncs.
AUTO_EVERY = timedelta(minutes=5)

_REPO = re.compile(
    r"^(?:(?:https?://)?(?:www\.)?github\.com/|(?:ssh://)?git@github\.com[:/])?"
    r"([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/([A-Za-z0-9._-]{1,100})(?:[/?#].*)?$",
    re.IGNORECASE,
)


class GitHubError(Exception):
    pass


class IssuesDisabled(GitHubError):
    pass


def parse_repo(link: str) -> str:
    """'https://github.com/owner/name/issues', 'git@github.com:owner/name.git' … -> 'owner/name'."""
    m = _REPO.match(link.strip())
    if m:
        name = re.sub(r"\.git$", "", m[2], flags=re.IGNORECASE)
        if name not in ("", ".", ".."):
            return f"{m[1]}/{name}"
    raise Invalid("That isn't a GitHub repository link. Use https://github.com/owner/name")


# --- HTTP ---------------------------------------------------------------------------------
class _SameHost(urllib.request.HTTPRedirectHandler):
    """Renamed repositories redirect within api.github.com. Never carry the token elsewhere."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.startswith(API + "/"):
            raise GitHubError("GitHub redirected to an unexpected address")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _http(url: str, headers: dict[str, str]) -> tuple[int, dict[str, str], bytes]:
    opener = urllib.request.build_opener(_SameHost)
    try:
        with opener.open(urllib.request.Request(url, headers=headers), timeout=20) as r:
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        raise GitHubError(f"Can't reach GitHub: {getattr(e, 'reason', e)}") from e


def _get(path: str, *, raw: bool = False, missing_ok: bool = False, **params: Any) -> Any:
    token = get_settings().github_token
    headers = {
        "Accept": "application/vnd.github.raw+json" if raw else "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "workspace-app",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    url = API + path + (f"?{urllib.parse.urlencode(params)}" if params else "")
    code, resp, body = _http(url, headers)
    if code == 200:
        return body.decode("utf-8", "replace") if raw else json.loads(body)
    if missing_ok and code == 404:
        return None
    if code == 410:
        raise IssuesDisabled("Issues are turned off for this repository")
    if code == 429 or (code == 403 and (resp.get("x-ratelimit-remaining") == "0" or "retry-after" in resp)):
        hint = "" if token else " Setting GITHUB_TOKEN on the server raises the limit."
        raise GitHubError(f"GitHub's request limit is used up. Try again later.{hint}")
    if code == 401:
        raise GitHubError("GitHub refused GITHUB_TOKEN. It may have expired.")
    if code in (403, 404):
        hint = "GITHUB_TOKEN may not have access to it." if token else "If it is private, set GITHUB_TOKEN on the server."
        raise GitHubError(f"GitHub repository not found. {hint}")
    raise GitHubError(f"GitHub answered with error {code}")


def fetch_repo(repo: str) -> dict[str, Any]:
    return _get(f"/repos/{repo}")


def fetch_open_issues(repo: str) -> list[dict[str, Any]]:
    """Open issues, oldest first, without pull requests (GitHub lists those as issues too)."""
    out: list[dict[str, Any]] = []
    for page in range(1, MAX_PAGES + 1):
        try:
            rows = _get(f"/repos/{repo}/issues", state="open", sort="created", direction="asc", per_page=PAGE, page=page)
        except IssuesDisabled:
            return []
        out += [i for i in rows if "pull_request" not in i]
        if len(rows) < PAGE:
            break
    return out


# README links: an image, then a link whose text may itself hold an image, then HTML src/href.
_FENCE = re.compile(r"(^(?:```|~~~).*?^(?:```|~~~)[^\n]*$)", re.MULTILINE | re.DOTALL)
_IMAGE = re.compile(r"(!\[[^\[\]]*\]\(<?)([^)\s>]+)")
_LINK = re.compile(r"((?<!!)\[(?:[^\[\]]|!\[[^\[\]]*\]\([^()]*\))*\]\(<?)([^)\s>]+)")
_HTML = re.compile(r"""(\b(src|href)\s*=\s*["'])([^"']+)""", re.IGNORECASE)


def absolute_links(markdown: str, repo: str, branch: str) -> str:
    """Point a README's relative links and images at GitHub, outside code blocks."""
    ref = urllib.parse.quote(branch)

    def absolute(target: str, image: bool) -> str:
        if re.match(r"[a-z][a-z0-9+.-]*:|//|#", target, re.IGNORECASE):
            return target
        base = f"https://raw.githubusercontent.com/{repo}/{ref}/" if image else f"https://github.com/{repo}/blob/{ref}/"
        return base + target.removeprefix("./").lstrip("/")

    def fix(text: str) -> str:
        text = _IMAGE.sub(lambda m: m[1] + absolute(m[2], True), text)
        text = _LINK.sub(lambda m: m[1] + absolute(m[2], False), text)
        return _HTML.sub(lambda m: m[1] + absolute(m[3], m[2].lower() == "src"), text)

    return "".join(p if i % 2 else fix(p) for i, p in enumerate(_FENCE.split(markdown)))


def fetch_readme(repo: str, branch: str) -> str:
    text = _get(f"/repos/{repo}/readme", raw=True, missing_ok=True) or ""
    return absolute_links(text.replace("\r\n", "\n"), repo, branch)[:MAX_TEXT]


_CHECKBOX = re.compile(r"\s*(?:[-*+]|\d+[.)])\s+\[([ xX])\](?:\s+(.*))?$")


def split_checklist(body: str) -> tuple[str, list[dict[str, Any]]]:
    """Take "- [ ] text" lines out of an issue's text and return them as subtasks ("- [x]" is
    ticked). If nothing follows the box, the next line is its text. Code blocks are left alone."""
    kept: list[str] = []
    items: list[dict[str, Any]] = []
    lines = body.split("\n")
    fence = ""
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        mark = line.strip()[:3]
        if mark in ("```", "~~~") and fence in ("", mark):
            fence = "" if fence else mark
        m = None if fence else _CHECKBOX.match(line)
        if not m:
            kept.append(line)
            continue
        text = (m[2] or "").strip()
        if not text and i < len(lines) and lines[i].strip() and not _CHECKBOX.match(lines[i]):
            text = lines[i].strip()
            i += 1
        if text:
            items.append({"text": text[:300], "done": m[1] != " "})
        if len(text) > 300:  # too long for a subtask: keep the full text in the description
            kept.append(text)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip() if items else body, items


# --- project <-> repository -----------------------------------------------------------------
def _sync_key(project_id: int) -> str:
    return f"github_sync:{project_id}"


def last_sync(db: Session, project: Project) -> datetime | None:
    """When this project's current repository was last checked."""
    row = db.get(Meta, _sync_key(project.id))
    if row is None or not row.value:
        return None
    repo, _, at = row.value.partition("|")
    return datetime.fromisoformat(at) if at and repo == project.github_repo else None


def _mark_synced(db: Session, project: Project) -> None:
    key = _sync_key(project.id)
    row = db.get(Meta, key)
    if row is None:
        row = Meta(key=key)
        db.add(row)
    row.value = f"{project.github_repo}|{utcnow().isoformat()}"
    db.flush()


def _add_issues(db: Session, project: Project, issues: list[dict[str, Any]]) -> int:
    """Add a card for each issue that never had one. A card you removed or moved to another
    project counts, so it doesn't come back."""
    prefix = f"{project.github_repo.lower()}#"
    seen: set[str] = set()
    q = (
        select(Task.github_ref, Task.project_id, Project.deleted_at, Project.github_repo)
        .outerjoin(Project, Project.id == Task.project_id)
        .where(Task.github_ref.startswith(prefix, autoescape=True))
    )
    for ref, project_id, project_deleted, other_repo in db.execute(q):
        elsewhere = project_id is not None and project_id != project.id
        # Another project for the same repository has its own cards; a deleted project's are gone.
        if elsewhere and (project_deleted or (other_repo or "").lower() == project.github_repo.lower()):
            continue
        seen.add(ref)
    added = 0
    for issue in issues:
        ref = f"{prefix}{issue['number']}"
        if ref in seen:
            continue
        seen.add(ref)
        description, checklist = split_checklist((issue.get("body") or "").replace("\r\n", "\n")[:MAX_TEXT])
        create_task(db, {
            "title": (issue.get("title") or "").strip()[:300] or f"Issue #{issue['number']}",
            "description_md": description,
            "checklist": checklist,
            "url": (issue.get("html_url") or "")[:500],
            "project_id": project.id,
            "status": "todo",
            "github_ref": ref,
        })
        added += 1
    return added


def sync_project(db: Session, project: Project, auto: bool = False) -> dict[str, Any]:
    if not project.github_repo:
        raise Invalid("This project has no GitHub repository. Add one in its settings.")
    last = last_sync(db, project)
    if auto and (not project.github_sync or (last and utcnow() - last < AUTO_EVERY)):
        return {"added": 0, "checked": False, "synced_at": last}
    issues = fetch_open_issues(project.github_repo)
    # Written before looking for existing cards: it takes SQLite's write lock, so two
    # syncs at once can't both add the same issue.
    _mark_synced(db, project)
    added = _add_issues(db, project, issues)
    return {"added": added, "checked": True, "synced_at": last_sync(db, project)}


def import_project(db: Session, link: str, name: str = "") -> tuple[Project, int]:
    """A new project from a repository: README as its About page, open issues as TODO cards."""
    meta = fetch_repo(parse_repo(link))
    repo = meta["full_name"]
    for p in db.scalars(select(Project).where(Project.deleted_at.is_(None), Project.github_repo != "")):
        if p.github_repo.lower() == repo.lower():
            raise Invalid(f'"{p.name}" is already linked to {repo}')
    readme = fetch_readme(repo, meta.get("default_branch") or "main")
    issues = fetch_open_issues(repo)
    project = create_project(db, {
        "name": name.strip()[:200] or meta["name"],
        "description_md": readme or meta.get("description") or "",
        "url": meta.get("html_url") or f"https://github.com/{repo}",
        "github_repo": repo,
        "github_sync": True,
        "tags": [],
    })
    _mark_synced(db, project)
    return project, _add_issues(db, project, issues)
