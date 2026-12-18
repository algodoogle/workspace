# Workspace

A self-hosted personal command center for life tasks, recurring errands, project Kanban boards, ideas and a job search. It also acts as a shared source of truth for Claude Code over MCP: Claude can read your boards, check and sort your email feed, and manage tasks.

**Core rule:** nothing happens automatically. There are no background jobs and no email writes, and recurring rules never generate tasks by themselves. Every change comes from a click or an explicit Claude Code tool call. The one exception is a project linked to GitHub: opening its page adds cards for new issues, unless you turn that off. Inbox suggestions and Claude's proposals wait in a **Triage Queue** until you approve them.

| Part | Stack |
|---|---|
| Backend | Python 3.10+, FastAPI, SQLAlchemy 2, SQLite (WAL), Alembic |
| Claude Code | MCP server (official Python SDK 2.x) at `/mcp`, Bearer auth |
| Frontend | SvelteKit 3 / Svelte 5 static PWA (`#lib` imports), IndexedDB cache + offline outbox |
| Email | Read-only Gmail API over OAuth (`gmail.readonly`), manual scans only; IMAP fallback |
| Deploy | One Docker container + an on-demand updater, one `/data` volume, image built by GitHub Actions |

## Run it on Unraid / Docker

Every push to `main` builds the image on GitHub ([.github/workflows/docker.yml](.github/workflows/docker.yml)) and publishes it as `ghcr.io/<owner>/<repo>:latest`. Unraid pulls that image, so the server never needs the source code.

**First install on Unraid** (Unraid terminal, or SSH):

```sh
mkdir -p /mnt/cache/appdata/workspace && cd /mnt/cache/appdata/workspace
# Put docker-compose.yml and .env (from .env.example) here. In .env set:
#   WORKSPACE_TOKEN, UPDATER_TOKEN (two different long random strings)
#   WORKSPACE_IMAGE=ghcr.io/<owner>/<repo>:latest   (lower case)
#   GMAIL_CLIENT_ID / GMAIL_CLIENT_SECRET            (see Email below)
docker login ghcr.io -u <github-user>     # private repo only; password = GitHub token with read:packages
docker compose pull && docker compose up -d
# open http://<server>:8080 and log in with WORKSPACE_TOKEN
```

The compose file maps `./data` to `/data`. Run it from a **cache/pool path** such as `/mnt/cache/appdata/workspace`, not a `/mnt/user/...` share: SQLite's WAL mode wants a real filesystem. The Docker Compose Manager plugin can run the same file from the Unraid web UI. Without compose, use the template in [unraid/workspace.xml](unraid/workspace.xml).

### Updates

- **Update now** (Settings > Version & updates) asks the `updater` container to pull the latest image and restart Workspace. The page reloads itself when the new version is up.
- The updater is [Watchtower](https://github.com/nicholas-fedor/watchtower) (the maintained fork; the original containrrr project was archived in December 2025) in HTTP API mode:
  - It never updates on a schedule, only when the app calls it with `UPDATER_TOKEN`.
  - It only touches containers labelled `com.centurylinklabs.watchtower.enable=true`.
  - Its port is not published outside the compose network.
  - It holds the Docker socket; the Workspace container never does.
- With the Unraid template instead of compose: use the Docker tab's **Check for updates**, which also works remotely through the Unraid web UI.
- Settings shows the running version (the commit it was built from).

Remote access: put the container behind Tailscale or WireGuard, or a reverse proxy with HTTPS. With HTTPS, set `COOKIE_SECURE=true`.

**Backups:** copy the `/data` folder. For a copy taken while the app runs:
`sqlite3 /data/workspace.db ".backup /data/backup-$(date +%F).db"`

## Connect Claude Code

```sh
claude mcp add --transport http workspace-app http://<server>:8080/mcp --header "Authorization: Bearer <WORKSPACE_TOKEN>"
```

Then ask Claude things like *"check my email and sort it"* or *"what's left on the Discord bot board?"*.

| Tool | What it does |
|---|---|
| `list_projects`, `get_project_context`, `get_project_board` | Read a project's board, task descriptions and Ideas/Notes (markdown or JSON) |
| `list_tasks`, `get_task` | List tasks by project, status, domain or tag; read one in full |
| `get_today`, `list_jobs`, `search` | Read the Today queue, the job pipeline, or search everything |
| `inbox_status`, `refresh_inbox` | Is email connected; check the mailbox now (the same read-only scan as the Refresh button) |
| `list_inbox`, `get_inbox_item` | The email feed: sender, subject, body and the suggested task for each email |
| `approve_inbox_item` | Accept a suggestion, optionally retitled, re-prioritised, given a due date or filed on a project board/column |
| `discard_inbox_items` | Dismiss emails that need nothing (a normal check never suggests them again) |
| `add_task`, `update_task`, `remove_task` | Add a life/job to-do or a board card, edit or move it, tick its checklist, or remove it |
| `propose_task` | Puts a task in the **Triage Queue** for you to approve |
| `add_idea` | Adds a note to a project's Ideas tab or the global inbox |
| `update_task_status` | Moves a task when you tell Claude it is started or done |

**Direct writes.** Set `MCP_DIRECT_WRITES=true` to let Claude add, edit and remove tasks and approve or discard email-feed items. With it off (the default), `add_task` is staged in the Triage Queue and the other write tools refuse with a message saying so. Either way Claude Code asks you before each tool call unless you allowed that tool. `remove_task` is a soft delete: the row stays in the database. Claude's changes appear in the open app straight away.

The mailbox itself is never changed: the Gmail grant is read-only, so "sorting" means deciding what each email becomes in the app. The same data is available over REST: `GET /api/projects/{id}/context` returns the markdown brief, and the API docs are at `/api/docs`.

## Email (read-only)

Gmail is read through the Gmail API with OAuth, using one scope: **`gmail.readonly`**. With that grant Google itself refuses any change, so the app can't send, delete, label or mark mail as read, whatever the code does. You can revoke access at any time from Settings or from your Google account, without changing your password.

**One-time Google setup** (about 10 minutes, free):
1. In [Google Cloud Console](https://console.cloud.google.com/), create a project, for example "Workspace".
2. **APIs & Services > Library:** enable the **Gmail API**.
3. **Google Auth Platform > Branding / Audience:** choose *External*, keep it in **Testing**, and add your own Gmail address as a test user.
4. **Data access:** add the scope `https://www.googleapis.com/auth/gmail.readonly`.
5. **Clients > Create client > Web application.** Add an authorized redirect URI. Google only accepts `https://…` or `http://localhost…`, for example:
   - `https://workspace.<your-tailnet>.ts.net/api/gmail/callback` (Tailscale Serve), or your reverse proxy's HTTPS address
   - `http://localhost:8000/api/gmail/callback` for local development
6. Put the client ID and secret in `GMAIL_CLIENT_ID` / `GMAIL_CLIENT_SECRET`. If you open the app at more than one address, also set `GMAIL_REDIRECT_URI` to the one you registered.
7. Open the app at that address, go to **Settings > Connect Gmail**, and approve.

While the Google app is in *Testing*, Google expires the refresh token after 7 days, and you press Connect Gmail again. Switching it to *In production* removes that limit. Because `gmail.readonly` is a restricted scope and the app isn't verified, Google then shows an "unverified app" warning on the consent screen, which you can click through for your own account. Check Google's current rules before you switch.

Then press **Refresh** in the home page's Email column, or **SCAN INBOX** on the Email tab, or run:

```sh
docker exec workspace python -m app.cli scan-inbox
```

How read-only is enforced ([backend/app/mail/gmail_api.py](backend/app/mail/gmail_api.py)):
- Only `gmail.readonly` is requested. A token that comes back with any broader Gmail scope is refused and not stored.
- Requests go through an allow-list: GET on the profile, message list and single message only.
- The sign-in uses a single-use `state` that expires after 10 minutes, plus PKCE.
- The refresh token lives in `/data/gmail_token.json` and is never returned by the API.

**IMAP fallback:** if Gmail OAuth isn't connected, `IMAP_USER` and `IMAP_PASSWORD` (a Gmail App Password) still work. That path is read-only in code ([imap_reader.py](backend/app/mail/imap_reader.py)): `EXAMINE`, `BODY.PEEK[]` only, and an allow-list that refuses STORE, COPY, MOVE, EXPUNGE, APPEND and SELECT. There is no SMTP code anywhere.

**Every unread email is treated as a potential task.** With `ANTHROPIC_API_KEY` set, each check sends every new unread email to Claude ([claude_review.py](backend/app/mail/claude_review.py)), which suggests one task: for a job alert from Indeed, Totaljobs and the like, a "Review 5 job alerts" task listing each role with its link; for a bill, "Pay … by …"; and so on. The suggestion appears in the Email feed, where you **Add** or **Discard** it; nothing is added by itself. The email text goes to the Claude API, and the calls are billed to that key. `CLAUDE_MODEL` picks the model (default `claude-opus-5-5`); `CLAUDE_EMAIL_REVIEW=false` turns the review off.

Without a key, or if a Claude call fails, deterministic rules ([parser.py](backend/app/mail/parser.py)) classify the email: job alerts, interview invites, offers, rejections, application confirmations, recruiter outreach, appointments, bills/rent and action items. An unread email no rule matches still gets a plain "Check email: …" suggestion. Read emails only go through the rules. On a normal check, Message-ID dedupe means an email is only suggested, and sent to Claude, once. **Recheck unread** looks at every unread email again, even ones seen before: pending and discarded suggestions are replaced with fresh ones (a new Claude review when enabled) and come back to the feed. Emails you already approved are left alone, so a recheck never makes a duplicate task.

## GitHub projects (read-only)

- **Import:** **+ Project** with a GitHub link makes a project from the repository. Its README becomes the About page and every open issue becomes a TODO card. `- [ ]` lines in an issue become the card's subtasks. Pull requests are left out.
- **Link an existing project:** open the project, then **Settings > GitHub repository**.
- **Sync:** opening a linked project adds a card for each open issue that doesn't have one yet, at most once every 5 minutes. **Sync issues** checks straight away, and you can turn the automatic check off in the project's settings. A card you delete or move elsewhere doesn't come back.

Nothing is written to GitHub: the app only makes GET requests to `api.github.com`, and never in the background. Public repositories work as they are. For private ones, set `GITHUB_TOKEN` to a fine-grained token with read-only **Contents** and **Issues** access.

## Deleted items

Deleting something shows an **Undo** button for a few seconds. After that, **Settings > Recently deleted** can restore it. Restoring a project brings its cards back with it.

## Develop

```powershell
# backend (port 8000)
cd backend
python -m venv .venv; .venv\Scripts\pip install -e ".[dev]"
$env:WORKSPACE_TOKEN="dev"; .venv\Scripts\alembic upgrade head
.venv\Scripts\uvicorn app.main:app --reload --port 8000
.venv\Scripts\pytest

# frontend (port 5173, proxies /api and /mcp to :8000)
cd frontend
npm install
npm run dev
npm run check; npm test
```

## How it fits together

- **Revisions:** every write stamps rows with a global `rev` and bumps their `version`. The server pushes "new rev" over SSE at `/api/events`, and clients pull `/api/sync?since=<rev>`.
- **Offline:** the PWA keeps everything in IndexedDB. Edits apply instantly and queue in an outbox, which is replayed in order on reconnect. Rows created offline get temporary ids, which are remapped when the server assigns real ones.
- **Conflicts:** a stale `version` returns 409 with the server's row. The client keeps the server copy and shows a conflict you can *re-apply* or *drop*. Nothing is merged silently.
- **Recurring rules:** a rule is "due" when `next_due <= today`. The Today queue shows one prompt per rule with ADD (make a task for this occurrence), DONE (log it) or SKIP. Each one advances `next_due`. Monthly rules on the 29th–31st clamp to the last day of shorter months.
- **Ideas:** the global inbox, plus a per-project Ideas/Notes tab. Promote turns an idea into a board subtask, life task, job task, job lead or new project in one transaction.
