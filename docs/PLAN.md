# Build plan and status

> The plan for the build, agreed 2026-12-17, with the state it was left in.
> The original requirements are in [SPEC.md](SPEC.md). Write down what you notice while using the app in [NOTES.md](NOTES.md).

## Status at a glance (2026-12-17)

| Phase | State |
|---|---|
| 1. Backend foundation (FastAPI, SQLite WAL, Alembic, REST, optimistic concurrency) | **Done.** Tested |
| 2. Frontend and design system (SvelteKit PWA, Kanban, Today, Jobs, Ideas, Triage, Recurring, Search, Settings) | **Done.** Checked in the browser |
| 3. Claude Code integration (MCP at `/mcp`, Bearer auth) | **Done.** Tested with a real MCP client over HTTP |
| 4. Docker / Unraid packaging | **Written but not built.** Docker isn't installed on the dev PC |
| 5. Read-only email triage (Gmail IMAP) | **Done.** Tested against a fake IMAP server only, not a real inbox |
| 6. PWA, offline and sync | **Done.** Offline add, reload and replay checked |

**Not done yet** (tracked on the *Workspace app* board):
- The repo is committed locally but not yet on GitHub. Publish it from GitHub Desktop; commits list only the owner as author.
- The Docker image hasn't run on Unraid yet. GitHub Actions builds it on every push to `main`; see README "Run it on Unraid".
- Gmail now uses OAuth with the read-only `gmail.readonly` scope (IMAP kept as a fallback). It needs a Google Cloud OAuth client before the first real scan.
- The PWA hasn't been installed on a phone. That needs HTTPS (Tailscale Serve or a reverse proxy).
- The Tauri desktop wrapper was deferred on purpose. The installed PWA covers desktop for now.

## Homepage and tabs (2026-12-17)

- The top bar has five tabs: **To-do** (`/today`), **Ideas**, **Projects** (`/projects`), **Jobs** (`/jobs`) and **Email** (`/triage`). The logo goes home (`g h`). Recurring is linked from the To-do tab and the home page.
- The home page (`/`) has three columns on desktop and one column below 1000px:
  1. **To do today**: due and undated to-dos, recurring rules that are due, board subtasks in an In Progress column, and job follow-ups and job tasks (`homeToday` in `views.ts`).
  2. **Email**: a Refresh button (the same read-only scan as SCAN INBOX) and one card per email suggestion. Each card can be added as a to-do, board subtask, job task, job, idea or project, or discarded (`EmailCard.svelte`, shared logic in `lib/triage.ts`).
  3. **Active projects**: a compact version of the projects table (`ProjectsTable.svelte`).
- The app itself is tracked as the **Workspace app** project on its own board.

## Board cards, email and updates (2026-12-17)

- **Checklists:** tasks have a `checklist` (migration `0002`). Tick boxes show on Kanban cards and are edited in the task editor. Ticking the last box moves the card to Done (client and server both enforce it).
- **+ Today** on a card sets its due date to today, so it shows in To do today. Clicking again clears it.
- **To-do tab groups:** the whole list is grouped by time (Today with overdue, Next 7 days, Next 30 days, All other with undated) or by tag. The choice is remembered per browser. Board cards appear once they have a date.
- **Tags:** clicking a tag opens its window: every task with it, plus rename, colour and delete. These apply to tasks, projects, ideas, jobs, recurring rules and pending suggestions, run on the server (`/api/tags/*`), and need a connection.
- **Display size:** 150% on 4K screens, 100% elsewhere, or whatever the top-bar slider is set to (per browser; click the percentage to go back to automatic). It is CSS `zoom`, set in `app.html`. Use `[data-narrow]` / `[data-phone]` for breakpoints instead of `@media` widths, and divide `vh` by `--ui-scale`.
- **Outbox fix:** a change queued while an earlier request for the same row is being sent is no longer merged into the in-flight op (which dropped it). It queues behind it and takes that response's version as its base.
- **Gmail OAuth:** `backend/app/mail/gmail_api.py`. Settings > Connect Gmail runs the Google sign-in (state + PKCE). Only `gmail.readonly` is requested; broader tokens are refused. The reader only issues GETs to an allow-list.
- **Updates:** `.github/workflows/docker.yml` publishes `ghcr.io/<owner>/<repo>`. `docker-compose.yml` adds a Watchtower (nickfedor fork) updater in HTTP API mode; Settings > Update now calls it. `/api/system` reports the version baked in at build time.

## Decisions made

| Area | Choice |
|---|---|
| Backend | Python FastAPI, SQLAlchemy 2, SQLite (WAL) in `/data/workspace.db`, Alembic migrations |
| Frontend | SvelteKit **3** / Svelte 5, built as a static SPA (`200.html` fallback) and served by FastAPI |
| Email | Gmail over IMAP with an app password, read-only, scanned only when you ask |
| Auth | One `WORKSPACE_TOKEN`: a Bearer token for the API and MCP, and an HttpOnly cookie for the web UI |
| Delivery | Phased, with every phase built in the first pass |

**Changes from the original plan:**
- **Code highlighting** uses highlight.js instead of Shiki, which is much smaller.
- **npm installed SvelteKit 3:**
  - Its config lives in `frontend/vite.config.ts`; there is no `svelte.config.js`.
  - Imports use `#lib/...` with explicit `.ts` extensions, mapped in `frontend/package.json` under `"imports"`.
  - The PWA plugin is wired with `withPwa()`.
- The service worker is registered by hand in `+layout.svelte`, and the manifest is linked in `app.html`.

## Core rule and how it is enforced

The app never acts on its own:
- There are no schedulers or background jobs.
- **Recurring rules** are "due" when `next_due <= today`, which is worked out when the page loads. The Today queue shows one prompt per rule with three buttons:
  - ADD makes a task for this occurrence.
  - DONE records it as done.
  - SKIP moves on.

  All three advance `next_due` past today. Monthly rules set for the 29th–31st fall on the last day of shorter months.
- **Inbox scans** run only when you press SCAN INBOX or run `python -m app.cli scan-inbox`.
- **Claude's suggestions and inbox items** go to the Triage Queue. You can edit them, then approve or discard. Discarded items are kept, so the same email is never suggested twice (dedupe by Message-ID).
- **MCP:**
  - `propose_task` always stages in Triage.
  - `add_task` writes directly only if `MCP_DIRECT_WRITES=true`, which is off by default.
  - `update_task`, `remove_task` (a soft delete), `approve_inbox_item` and `discard_inbox_items` also need `MCP_DIRECT_WRITES=true`; with it off they refuse.
  - `refresh_inbox` runs the same manual, read-only scan as the button. It is still only ever started by a request.
- **Email is read-only in code:**
  - The mailbox is opened with `EXAMINE`.
  - Bodies are fetched with `BODY.PEEK[]` only.
  - The `ReadOnlyIMAP` allow-list refuses STORE, COPY, MOVE, EXPUNGE, APPEND, plain SELECT, and any non-PEEK FETCH.
  - There is no SMTP code.

## Data model

Every row has `id, created_at, updated_at, version, rev, deleted_at` (soft delete).

| Table | Key fields |
|---|---|
| `projects` | name, description_md, status (active/on_hold/done), priority, next_action, tags, url |
| `columns` | project_id, name, position, is_done. Defaults: TODO, In Progress, On Hold, Done |
| `tasks` | title, description_md, status, priority, tags, due_at (local time), url, domain (life/project/job), project_id, column_id, position, recurrence_id, job_id, origin (user/claude/inbox), completed_at |
| `jobs` | company, role, url, stage (new/applied/interview/followup/closed), next_action, next_action_at, applied_at, contact, notes_md |
| `recurring_rules` | title, freq (daily/weekly/monthly/yearly), interval, anchor_date, next_due, last_done_at, active |
| `ideas` | body_md, tags, project_id (null means the global inbox), status (open/promoted/archived), promoted_to_type and promoted_to_id |
| `triage_items` | source (email/claude), source_ref, proposed_type, payload JSON, status, reason, snippet |
| `meta` | the `rev` counter, the inbox scan cursor and tag colours |

## How sync works

- **Revisions:** each write takes a new value from a global `rev` counter and bumps the row's `version`.
- **Live updates:** after a commit, the server announces the new rev over SSE at `/api/events`. Clients then pull `GET /api/sync?since=<rev>`.
- **Instant edits:** the client keeps every entity in memory and in IndexedDB. Edits show immediately and are saved in a queue (the outbox).
- **Replay:** the outbox is replayed in order when the connection returns.
  - Rows created offline get negative temporary ids, which are swapped for real ids once the server assigns them.
  - Several edits to the same row while offline are merged into one.
- **Conflicts:** a stale `version` gets a 409 response. The app keeps the server's copy and shows the conflict in the sync panel, where you can **re-apply** your change or **drop** it.

## Map of the code

| Path | What it does |
|---|---|
| `backend/app/main.py` | App factory, `/mcp` gate (Bearer), lifespan, SPA serving |
| `backend/app/api/routes.py`, `api/crud.py` | REST endpoints (generic CRUD + actions) |
| `backend/app/services/` | `items.py` (tasks/boards), `recurrence.py`, `promote.py`, `triage.py`, `tags.py` (rename, delete, colour), `views.py` (portfolio, today, context, search, sync) |
| `backend/app/mcp_server.py` | MCP tools (MCP SDK 2.x `MCPServer`) |
| `backend/app/mail/` | `imap_reader.py` (read-only client), `parser.py` (rule classifier), `scan.py` |
| `backend/app/db.py` | Engine, WAL pragmas, rev/version stamping, SSE publish on commit |
| `frontend/src/lib/store.svelte.ts` | Client store and sync engine (outbox, conflicts, SSE) |
| `frontend/src/lib/views.ts`, `outbox.ts` | Pure view and outbox logic (unit-tested) |
| `frontend/src/lib/styles/tokens.css` | Design tokens (colours, type, zero radius) |
| `frontend/src/lib/components/` | KeyButton, KanbanBoard, TaskEditor, IdeaList, SyncIndicator, … |
| `frontend/src/routes/` | `/` (home: To do today · Email · Active projects), `/today` (To-do tab), `/ideas`, `/projects` + `/projects/[id]`, `/triage` (Email tab), `/jobs`, `/recurring`, `/search`, `/settings` |
| `Dockerfile`, `docker-compose.yml`, `unraid/workspace.xml` | Deployment |

## Running it

- **Local preview:** the `workspace` entry in `.claude/launch.json` runs uvicorn on port 8000 and serves `frontend/build`. Settings come from the root `.env`, which is gitignored and holds a generated dev token. Demo data lives in `data/`.
- **Frontend development:** the `frontend-dev` entry runs Vite on port 5173 and proxies `/api` and `/mcp` to port 8000.
- **Rebuilding the UI** for the port-8000 server: `npm --prefix frontend run build`.
- **Unraid:**
  1. Copy the repo to the server.
  2. Set `WORKSPACE_TOKEN` in `.env`.
  3. Run `docker compose up -d --build`.

  Map `/data` to a cache or pool path, such as `/mnt/cache/appdata/workspace`, not to a `/mnt/user` share.
- **Claude Code:** `claude mcp add --transport http workspace-app http://<server>:8080/mcp --header "Authorization: Bearer <WORKSPACE_TOKEN>"`

## Verification done

- **Backend:** `pytest` passes 42 tests covering:
  - CRUD and 409 conflicts
  - Recurrence edge cases
  - Promote and triage
  - The sync cursor
  - MCP tools, including that `add_task` is refused when direct writes are off
  - IMAP: write commands are refused, only PEEK fetches are allowed, and repeat scans are deduped
- **Frontend:** `npm run check` is clean, `npm test` passes 11 tests, and `npm run build` succeeds.
- **In the browser:**
  - Login, recurring DONE, ticking a task, and Kanban drag (saved on the server) all work.
  - An MCP proposal reached Triage live, and after editing and approval it landed on the board.
  - Markdown with Python highlighting renders.
  - Offline: adding a task, reloading, then reconnecting replayed the change with no duplicates.
  - The light theme works.

## Known gaps and ideas for later

- Two task-ordering corner cases:
  - Card positions are midpoint floats and are never renormalised.
  - Cross-column reordering only stores the moved card.
- After a new build, the service worker update applies one page load late.
- The email classifier is rule-based (English keywords). Expect to tune `backend/app/mail/parser.py` against your real inbox.
- Jobs move between stages with ‹ › buttons, not drag and drop.
- There's no undo apart from the conflict panel. Deletes are soft (`deleted_at`) on the server but have no restore UI.
- The search page filters locally. The `/api/search` endpoint exists and is used by MCP.
- The Tauri desktop wrapper is not built.
