# Product Specification: Personal Life, Project, Job Search & Agent Workspace

> The original specification, as given at the start of the project (2026-12-17).
> See [PLAN.md](PLAN.md) for how it was built and what differs.

## 1. Overview & Philosophy

A self-hosted, multiplatform personal command center designed to manage everyday life tasks, recurring errands, active technical projects, ideas, and a job search. It functions as a quiet, deterministic workspace—acting as a single source of truth for both the user and Claude Code—without autonomous background actions.

**Core Rule (Strict Explicit Control):** The application never creates, modifies, deletes, or sends anything automatically. Every action—including inbox parsing, recurring task generation, and agent task creation—requires an explicit user instruction or approval.

## 2. Functional Requirements

### 2.1 Unified Life, Project & Job Search Tracking

**Top-Level Portfolio View:** A high-density, list-style overview split cleanly into three domains, showing status, priority, and next action:

- **Personal & Life (Standalone & Recurring):** Day-to-day chores, errands, and admin (e.g., do the laundry, unpack from move, pay rent [recurring], go to shops, attend appointments).
- **Active Projects:** Technical and creative builds (e.g., make VR game, make portfolio website, mod for Factorio, update Discord bot).
- **Job Search Pipeline:** Dedicated tracking stages (New Jobs, Applied, Interviews, Follow-ups, Closed) alongside standalone job tasks (e.g., apply for a job).

**Subtask Kanban Board:** Every project opens into a modular Kanban board with customizable columns (default: TODO, In Progress, On Hold, Done).

**Quick-Life / Today Queue:** A flat, friction-free daily list for one-off chores, errands, and due recurring tasks so you don't need to create a full project board just to go to the shops.

**Recurring Tasks:** Support for simple recurrence rules (e.g., Monthly for paying rent, Weekly for laundry) with explicit reset/prompt behavior rather than silent clutter.

**Task Metadata:** Support for titles, markdown/code descriptions, tags/labels (e.g., #errand, #python, #godot, #job), target dates/times (for appointments), linked job/project URLs, and a simple status toggle.

### 2.2 Idea Space (Scratchpad & Backlog)

**Global Idea Inbox:** A fast-capture area for completely new project ideas, life reminders, or career leads before they become formal tasks or projects.

**Project-Scoped Ideas:** Each active project has a dedicated Ideas / Notes tab for brainstorming, architecture notes, and rough thoughts separate from executable subtasks.

**Promote to Task:** One-click conversion from an idea entry into a Kanban subtask, a standalone life task, or a new top-level project.

### 2.3 Claude Code Integration

**Read Context:** Expose structured project data (active tasks, statuses, descriptions, and the project's Idea Space) to Claude Code so it can immediately understand what it is working on.

**Write Tasks (Approval-Gated or Explicit Call):** Allow Claude Code to propose or add new subtasks directly to a project's Kanban board (or stage them in the Triage Queue) when invoked during a coding session.

**Implementation Interface:** Support via a local/authenticated REST API and/or an MCP (Model Context Protocol) server endpoint that Claude Code can connect to seamlessly.

### 2.4 Read-Only Email Inbox Ingestion

**Strict Read-Only Access:** Connects to the user's email inbox (IMAP or read-only OAuth scope) strictly to fetch and read messages. Zero capability to send, reply, forward, mark as read/unread, delete, or alter emails.

**On-Demand Scanning:** Inbox scanning is triggered manually by the user (e.g., clicking a SCAN INBOX button or running a CLI command).

**Triage Queue:** Potential tasks (e.g., recruiter replies, interview invites, appointment confirmations, rent/bill reminders, project action items) are parsed into a staging queue where the user explicitly approves, edits, or discards them before they enter the Kanban board, Life Queue, or Job Search tracker.

## 3. Architecture & Deployment

**Self-Hosted Backend (Unraid / Docker):**

- Packaged as a single lightweight docker-compose stack (or single container) ready to deploy on Unraid.
- Persistent data stored in a single mounted volume (e.g., SQLite with WAL mode or PostgreSQL) for easy Unraid backups.

**Cross-Platform Client & Sync:**

- Runs smoothly on Windows, Linux, and Mobile (iOS/Android).
- Responsive Progressive Web App (PWA) or Tauri/Electron desktop wrapper paired with the mobile web app, syncing in real time against the Unraid backend (accessible remotely via Tailscale, WireGuard, or reverse proxy).
- Offline-tolerant local caching with clean sync resolution upon reconnect.

## 4. Visual & Industrial Design Language

A blend of Teenage Engineering / Dieter Rams hardware minimalism and Sublime Text developer aesthetics—functional, tactile, fast, and unpretentious.

**Layout & Framing:**

- Clean enclosures, strict restrained grids, and clear typographic hierarchy—avoiding sterile corporate SaaS bloat.
- Zero-radius (0px) or razor-sharp framing (1px solid borders instead of soft drop shadows).

**Color System (Industrial Hardware + Sublime Text Syntax):**

- **Base:** Stark blacks (#111111), crisp off-whites (#F4F4F0), dark slate/charcoal editor surfaces (#272822 Monokai-style option), and raw brushed-aluminum grays (#D8D8D4 / #2A2A2A).
- **Primary Accent:** High-visibility safety orange (#FF4F00) for primary actions, active states, and alerts.
- **Contextual Syntax Highlighting (Sublime Text / Python-inspired):** Use purposeful code-editor accents to visually categorize tasks, tags, and statuses at a glance:
  - Keywords / High Priority / Job Apps: Magenta/Pink (#F92672) or Safety Orange (#FF4F00)
  - Strings / Notes / Ideas: Warm Yellow (#E6DB74)
  - Functions / Active Projects: Acid Green (#A6E22E) or Phosphor LCD Green
  - Types / Metadata / Life Errands: Cyan (#66D9EF)
  - Comments / On Hold / Completed: Muted Slate Gray (#75715E)
- **Code Blocks:** Full Python (and multi-language) syntax highlighting inside task descriptions and project Idea Space notes.

**Typography & Micro-Interfaces:**

- Monospace fonts (Consolas) and tabular numerals for task IDs, timestamps, counters, recurring schedules, and specs.
- Crisp, minimalist geometric iconography.
- **Tactile Feedback:** Buttons and toggles styled like micro-switches or calculator keys with crisp state changes; subtle status indicators and simple pictograms for build/sync/inbox states that keep the interface approachable and responsive rather than intimidating.

## 5. Non-Goals / Out of Scope

- No autonomous AI agents modifying the board or emailing people in the background.
- No email client features (composing, replying, organizing folders).
- No heavy multi-user team collaboration or enterprise permissions (strictly single-user focused).
