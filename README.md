# Workspace

A self-hosted personal command center for life tasks, recurring errands, project Kanban boards, ideas and a job search. It also acts as a shared source of truth for Claude Code over MCP.

**Core rule:** nothing happens automatically. There are no background jobs and no email writes, and recurring rules never generate tasks by themselves. Every change comes from a click or an explicit Claude Code tool call. Inbox suggestions and Claude's proposals wait in a **Triage Queue** until you approve them.

| Part | Stack |
|---|---|
| Backend | Python 3.10+, FastAPI, SQLAlchemy 2, SQLite (WAL), Alembic |
| Claude Code | MCP server (official Python SDK 2.x) at `/mcp`, Bearer auth |
| Frontend | SvelteKit 3 / Svelte 5 static PWA (`#lib` imports), IndexedDB cache + offline outbox |
| Email | Read-only IMAP (Gmail app password), manual scans only |
| Deploy | One Docker container, one `/data` volume |

## Run it on Unraid / Docker

```sh
cp .env.example .env               # set WORKSPACE_TOKEN (and IMAP_* for email)
docker compose up -d --build
# open http://<server>:8080 and log in with the token
```

On Unraid, copy the repo to the server and run `docker build -t workspace:latest .`. Then either use `docker compose` or add the template in [unraid/workspace.xml](unraid/workspace.xml). Map `/data` to a **cache/pool path** such as `/mnt/cache/appdata/workspace`, not a `/mnt/user/...` share. SQLite's WAL mode wants a real filesystem.

Remote access: put the container behind Tailscale or WireGuard, or a reverse proxy with HTTPS. With HTTPS, set `COOKIE_SECURE=true`.

**Backups:** copy the `/data` folder. For a copy taken while the app runs:
`sqlite3 /data/workspace.db ".backup /data/backup-$(date +%F).db"`

## Connect Claude Code

```sh
claude mcp add --transport http workspace http://<server>:8080/mcp --header "Authorization: Bearer <WORKSPACE_TOKEN>"
```

| Tool | What it does |
|---|---|
| `list_projects`, `get_project_context`, `get_project_board` | Read a project's board, task descriptions and Ideas/Notes (markdown or JSON) |
| `get_today`, `list_jobs`, `search` | Read the Today queue, the job pipeline, or search everything |
| `propose_task` | Puts a task in the **Triage Queue** for you to approve |
| `add_task` | Writes to a board column directly, only if `MCP_DIRECT_WRITES=true`; otherwise it is staged in Triage |
| `add_idea` | Adds a note to a project's Ideas tab or the global inbox |
| `update_task_status` | Moves a task when you tell Claude it is started or done |

There are no delete tools. The same data is available over REST: `GET /api/projects/{id}/context` returns the markdown brief, and the API docs are at `/api/docs`.

## Email (read-only)

Turn on 2-step verification for the Gmail account, create an App Password, and set `IMAP_USER` and `IMAP_PASSWORD`. Then press **SCAN INBOX** on the Triage page, or run:

```sh
docker exec workspace python -m app.cli scan-inbox
```

The read-only guarantee is enforced in code ([backend/app/mail/imap_reader.py](backend/app/mail/imap_reader.py)):
- The mailbox is opened with `EXAMINE`.
- Bodies are fetched with `BODY.PEEK[]`, which never sets the `\Seen` flag.
- An allow-list refuses STORE, COPY, MOVE, EXPUNGE, APPEND, SELECT and any non-PEEK FETCH.
- There is no SMTP code.

Messages are classified by deterministic rules ([parser.py](backend/app/mail/parser.py)) into interview invites, offers, rejections, application confirmations, recruiter outreach, appointments, bills/rent and action items. Message-ID dedupe means a discarded suggestion is never suggested again.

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
