/**
 * Client data store + sync engine.
 *
 * - All entities live in memory (and IndexedDB), so every view works offline.
 * - Writes apply locally at once and go to an outbox, which is replayed in order.
 * - A 409 (stale version) keeps the server copy and records a conflict for the user
 *   to re-apply or discard. Nothing is merged silently.
 * - The server pushes "new revision" over SSE; the client then pulls /api/sync?since=rev.
 */
import * as idb from './idb';
import { enqueueDelete, enqueuePatch, opKey, rebaseAfter, remapOp, tempId } from './outbox';
import {
	ENTITY_NAMES,
	type ChecklistItem,
	type Column,
	type ConflictInfo,
	type DeletedItem,
	type Entities,
	type EntityName,
	type OutboxOp,
	type Project,
	type Row,
	type SearchResults,
	type Task,
	type TaskStatus
} from './types';

type Tables = { [K in EntityName]: Record<number, Entities[K]> };

const PATHS: Record<EntityName, string> = {
	projects: '/api/projects',
	columns: '/api/columns',
	tasks: '/api/tasks',
	jobs: '/api/jobs',
	recurring: '/api/recurring',
	ideas: '/api/ideas',
	triage: '/api/triage'
};

const DEFAULTS: { [K in EntityName]: Partial<Entities[K]> } = {
	projects: { description_md: '', status: 'active', priority: 'normal', next_action: '', tags: [], url: '', position: 0, github_repo: '', github_sync: true },
	columns: { position: 0, is_done: false },
	tasks: {
		description_md: '', status: 'todo', priority: 'normal', tags: [], due_at: null, url: '', domain: 'life',
		project_id: null, column_id: null, position: 0, recurrence_id: null, job_id: null, origin: 'user', completed_at: null
	},
	jobs: {
		role: '', url: '', stage: 'new', priority: 'normal', next_action: '', next_action_at: null, applied_at: null,
		contact: '', notes_md: '', tags: [], position: 0
	},
	recurring: { description_md: '', domain: 'life', priority: 'normal', tags: [], project_id: null, freq: 'weekly', interval: 1, last_done_at: null, active: true },
	ideas: { tags: [], project_id: null, status: 'open', origin: 'user', promoted_to_type: null, promoted_to_id: null },
	triage: { status: 'pending', reason: '', snippet: '', payload: {}, source_ref: null, received_at: null, resolved_type: null, resolved_id: null }
};

export class HttpError extends Error {
	constructor(public status: number, public data: any) {
		super(typeof data?.detail === 'string' ? data.detail : `HTTP ${status}`);
	}
}

async function request(method: string, path: string, body?: unknown): Promise<any> {
	const res = await fetch(path, {
		method,
		credentials: 'same-origin',
		headers: body !== undefined ? { 'Content-Type': 'application/json' } : undefined,
		body: body !== undefined ? JSON.stringify(body) : undefined
	});
	const text = await res.text();
	let data: any = null;
	try {
		data = text ? JSON.parse(text) : null;
	} catch {
		data = text;
	}
	if (!res.ok) throw new HttpError(res.status, data);
	return data;
}

const TAG_COLORS_KEY = 'ws-tag-colors';

function cachedTagColors(): Record<string, string> {
	try {
		return JSON.parse(localStorage.getItem(TAG_COLORS_KEY) ?? '{}');
	} catch {
		return {};
	}
}

interface ToastAction {
	label: string;
	run: () => void;
}

/** What to call a row in a message. */
function rowTitle(row: object): string {
	const r = row as Record<string, string | undefined>;
	return (r.title ?? r.name ?? r.company ?? r.body_md?.trim().split('\n')[0] ?? 'item').slice(0, 60);
}

function nowIso(): string {
	return new Date().toISOString().slice(0, 19);
}

class Workspace {
	data = $state<Tables>({ projects: {}, columns: {}, tasks: {}, jobs: {}, recurring: {}, ideas: {}, triage: {} });
	rev = $state(0);
	outbox = $state<OutboxOp[]>([]);
	conflicts = $state<ConflictInfo[]>([]);
	online = $state(typeof navigator === 'undefined' ? true : navigator.onLine);
	syncing = $state(false);
	authed = $state<'unknown' | 'yes' | 'no'>('unknown');
	ready = $state(false);
	imapConfigured = $state(false);
	directWrites = $state(false);
	toast = $state<{ text: string; tone: 'ok' | 'warn' | 'err'; action?: ToastAction } | null>(null);

	/** Colours chosen for tags: palette name or #rrggbb. Tags not listed use the automatic colour. */
	tagColors = $state<Record<string, string>>(cachedTagColors());
	/** The tag whose window is open (see TagWindow). */
	openTag = $state<string | null>(null);

	#es: EventSource | null = null;
	#flushing = false;
	/** Key of the op being sent right now (it must not be merged into). */
	#inFlight: string | null = null;
	#pullTimer: ReturnType<typeof setTimeout> | null = null;
	#toastTimer: ReturnType<typeof setTimeout> | null = null;
	#started = false;

	// ---- lifecycle ---------------------------------------------------------------
	async start() {
		if (this.#started) return;
		this.#started = true;
		if (idb.available) {
			try {
				const { rows, outbox, rev } = await idb.loadAll();
				for (const name of ENTITY_NAMES) {
					const table: Record<number, Row> = {};
					for (const r of rows[name]) table[r.id] = r;
					(this.data as any)[name] = table;
				}
				this.outbox = outbox;
				this.rev = rev;
			} catch (e) {
				console.warn('cache unavailable', e);
			}
		}
		this.ready = true;
		window.addEventListener('online', () => this.goOnline());
		window.addEventListener('offline', () => (this.online = false));
		document.addEventListener('visibilitychange', () => {
			if (document.visibilityState === 'visible') this.goOnline();
		});
		await this.checkAuth();
	}

	async checkAuth() {
		try {
			const me = await request('GET', '/api/auth/me');
			this.authed = 'yes';
			this.online = true;
			this.imapConfigured = !!me.imap_configured;
			this.directWrites = !!me.mcp_direct_writes;
			await this.flush();
			await this.pull();
			this.connectEvents();
		} catch (e) {
			if (e instanceof HttpError && e.status === 401) this.authed = 'no';
			else {
				// offline: run from cache if we have one
				this.online = false;
				this.authed = this.rev > 0 ? 'yes' : 'unknown';
			}
		}
	}

	async login(token: string) {
		await request('POST', '/api/auth/login', { token });
		await this.checkAuth();
	}

	async logout() {
		await request('POST', '/api/auth/logout').catch(() => {});
		this.#es?.close();
		if (idb.available) await idb.clearAll();
		localStorage.removeItem(TAG_COLORS_KEY);
		location.reload();
	}

	goOnline() {
		if (this.authed === 'no') return;
		this.checkAuth();
	}

	connectEvents() {
		if (this.#es) return;
		const es = new EventSource('/api/events', { withCredentials: true });
		es.addEventListener('rev', (ev) => {
			const rev = Number((ev as MessageEvent).data);
			if (rev > this.rev) this.schedulePull();
		});
		es.onopen = () => (this.online = true);
		es.onerror = () => {
			if (es.readyState === EventSource.CLOSED) {
				this.#es = null;
				this.online = false;
				setTimeout(() => this.goOnline(), 5000);
			}
		};
		this.#es = es;
	}

	schedulePull() {
		if (this.#pullTimer) return;
		this.#pullTimer = setTimeout(() => {
			this.#pullTimer = null;
			this.pull();
		}, 150);
	}

	notify(text: string, tone: 'ok' | 'warn' | 'err' = 'ok', action?: ToastAction) {
		this.toast = { text, tone, action };
		if (this.#toastTimer) clearTimeout(this.#toastTimer);
		this.#toastTimer = setTimeout(() => (this.toast = null), action ? 8000 : 3500);
	}

	// ---- sync ----------------------------------------------------------------------
	async pull() {
		if (this.outbox.length) {
			await this.flush();
			if (this.outbox.length) return; // still offline / blocked
		}
		this.syncing = true;
		try {
			const res = await request('GET', `/api/sync?since=${this.rev}`);
			this.online = true;
			for (const name of ENTITY_NAMES) this.absorb(name, res[name] as Row[]);
			if (res.tag_colors) {
				this.tagColors = res.tag_colors;
				localStorage.setItem(TAG_COLORS_KEY, JSON.stringify(res.tag_colors));
			}
			this.rev = res.rev;
			if (idb.available) await idb.setRev(res.rev);
		} catch (e) {
			if (e instanceof HttpError && e.status === 401) this.authed = 'no';
			else if (!(e instanceof HttpError)) this.online = false;
		} finally {
			this.syncing = false;
		}
	}

	/** Merge server rows into the store (and cache). Deleted rows are dropped. */
	absorb(name: EntityName, rows: Row[]) {
		if (!rows?.length) return;
		const table = this.data[name] as Record<number, Row>;
		const keep: Row[] = [];
		const drop: number[] = [];
		for (const r of rows) {
			if (r.deleted_at) {
				delete table[r.id];
				drop.push(r.id);
			} else {
				table[r.id] = r;
				keep.push(r);
			}
		}
		if (idb.available) idb.putRows(name, keep, drop);
	}

	/** Write a locally changed row to the cache so it survives an offline reload. */
	#persistRow(entity: EntityName, row: Row | undefined) {
		if (idb.available && row) idb.putRows(entity, [$state.snapshot(row) as Row]);
	}

	async #persistOutbox() {
		if (idb.available) await idb.saveOutbox($state.snapshot(this.outbox) as OutboxOp[]);
	}

	#enqueue(next: OutboxOp[]) {
		this.outbox = next;
		this.#persistOutbox();
		this.flush();
	}

	async flush() {
		if (this.#flushing || !this.outbox.length) return;
		this.#flushing = true;
		this.syncing = true;
		const ids = new Map<number, number>();
		try {
			while (this.outbox.length) {
				const op = remapOp($state.snapshot(this.outbox[0]) as OutboxOp, ids);
				this.#inFlight = op.key;
				try {
					const res = await request(op.method, op.path, op.body);
					this.online = true;
					this.#applyResult(op, res, ids);
					if (res && typeof res.version === 'number') this.outbox = rebaseAfter(this.outbox, op.key, res.version);
				} catch (e) {
					if (!(e instanceof HttpError)) {
						this.online = false; // network down: keep the op, try later
						break;
					}
					if (e.status === 401) {
						this.authed = 'no';
						break;
					}
					await this.#reject(op, e);
				}
				this.outbox = this.outbox.slice(1).map((o) => remapOp($state.snapshot(o) as OutboxOp, ids));
				await this.#persistOutbox();
			}
		} finally {
			this.#inFlight = null;
			this.#flushing = false;
			this.syncing = false;
		}
	}

	#applyResult(op: OutboxOp, res: any, ids: Map<number, number>) {
		if (op.entity && res && typeof res.id === 'number' && typeof res.version === 'number') {
			const table = this.data[op.entity] as Record<number, Row>;
			if (op.tempId !== undefined) {
				ids.set(op.tempId, res.id);
				if (op.entity === 'projects') {
					// drop placeholder columns; the real ones arrive with the next pull
					for (const c of Object.values(this.data.columns)) {
						if (c.id < 0 && c.project_id === op.tempId) {
							delete this.data.columns[c.id];
							if (idb.available) idb.putRows('columns', [], [c.id]);
						}
					}
				}
				delete table[op.tempId];
				if (idb.available) idb.putRows(op.entity, [], [op.tempId]);
				this.#rewriteTempRefs(op.tempId, res.id);
			}
			this.absorb(op.entity, [res]);
		}
		this.schedulePull();
	}

	/** After a temp row gets its real id, fix references held by other local rows. */
	#rewriteTempRefs(temp: number, real: number) {
		for (const name of ENTITY_NAMES) {
			const table = this.data[name] as Record<number, any>;
			for (const row of Object.values(table)) {
				for (const k of ['project_id', 'column_id', 'job_id', 'recurrence_id']) {
					if (row[k] === temp) row[k] = real;
				}
			}
		}
	}

	async #reject(op: OutboxOp, e: HttpError) {
		const current = e.status === 409 ? ((e.data?.current as Row) ?? null) : null;
		if (current && op.entity) this.absorb(op.entity, [current]);
		else if (op.entity && op.tempId !== undefined) {
			delete (this.data[op.entity] as Record<number, Row>)[op.tempId];
			if (idb.available) idb.putRows(op.entity, [], [op.tempId]);
		} else if (op.entity) {
			// restore the server's copy of the row the op touched
			const m = op.path.match(/^\/api\/[a-z]+\/(\d+)/);
			if (m) {
				try {
					this.absorb(op.entity, [await request('GET', `${PATHS[op.entity]}/${m[1]}`)]);
				} catch {
					/* ignore */
				}
			}
		}
		if (!op.entity) this.schedulePull();
		this.conflicts = [
			...this.conflicts,
			{ op, current, entity: op.entity, message: e.status === 409 ? 'Changed elsewhere first' : e.message }
		];
		this.notify(e.status === 409 ? `Conflict: ${op.label}` : `Rejected: ${op.label} (${e.message})`, 'err');
	}

	reapply(c: ConflictInfo) {
		const op = { ...c.op, key: opKey(), at: Date.now() };
		if (op.body && 'version' in op.body && c.current) op.body = { ...op.body, version: c.current.version };
		this.conflicts = this.conflicts.filter((x) => x !== c);
		this.#enqueue([...this.outbox, op]);
	}

	dismissConflict(c: ConflictInfo) {
		this.conflicts = this.conflicts.filter((x) => x !== c);
	}

	// ---- generic writes -----------------------------------------------------------
	create<K extends EntityName>(
		entity: K,
		body: Partial<Entities[K]>,
		label?: string,
		sendBody?: Record<string, unknown>
	): Entities[K] {
		const id = tempId();
		const row = {
			...(DEFAULTS[entity] as object),
			...body,
			id,
			version: 0,
			rev: 0,
			created_at: nowIso(),
			updated_at: nowIso(),
			deleted_at: null,
			_pending: true
		} as unknown as Entities[K];
		(this.data[entity] as Record<number, Row>)[id] = row;
		this.#persistRow(entity, row);
		this.#enqueue([
			...this.outbox,
			{ key: opKey(), method: 'POST', path: PATHS[entity], body: sendBody ?? (body as Record<string, unknown>), entity, tempId: id, label: label ?? `create ${entity}`, at: Date.now() }
		]);
		return row;
	}

	update<K extends EntityName>(entity: K, id: number, patch: Partial<Entities[K]>, label?: string) {
		const table = this.data[entity] as Record<number, Row>;
		const row = table[id];
		if (!row) return;
		Object.assign(row, patch, { _pending: true, updated_at: nowIso() });
		this.#persistRow(entity, row);
		const path = `${PATHS[entity]}/${id}`;
		const op: OutboxOp = {
			key: opKey(), method: 'PATCH', path, entity, label: label ?? `edit ${entity}`, at: Date.now(),
			body: { ...(patch as Record<string, unknown>), version: row.version }
		};
		this.#enqueue(enqueuePatch(this.outbox, op, path, id < 0 ? id : undefined, this.#inFlight));
	}

	remove<K extends EntityName>(entity: K, id: number, label?: string) {
		const table = this.data[entity] as Record<number, Row>;
		const row = table[id];
		if (!row) return;
		const copy = $state.snapshot(row) as Entities[K];
		delete table[id];
		if (idb.available) idb.putRows(entity, [], [id]);
		const op: OutboxOp = {
			key: opKey(), method: 'DELETE', path: `${PATHS[entity]}/${id}?version=${row.version}`, entity,
			label: label ?? `delete ${entity}`, at: Date.now()
		};
		this.#enqueue(enqueueDelete(this.outbox, op, id < 0 ? id : undefined));
		this.notify(`Deleted "${rowTitle(copy)}"`, 'ok', { label: 'Undo', run: () => this.#undoRemove(entity, copy, op.key) });
	}

	#undoRemove<K extends EntityName>(entity: K, row: Entities[K], deleteKey: string) {
		this.toast = null;
		if (this.outbox.some((o) => o.key === deleteKey) && this.#inFlight !== deleteKey) {
			// The delete hasn't been sent yet: take it back.
			this.outbox = this.outbox.filter((o) => o.key !== deleteKey);
			this.#persistOutbox();
			(this.data[entity] as Record<number, Row>)[row.id] = row;
			this.#persistRow(entity, row);
		} else if (row.id < 0) {
			// The server never knew this row: make it again.
			const { id: _i, version: _v, rev: _r, created_at: _c, updated_at: _u, deleted_at: _d, _pending: _p, ...body } = row as any;
			if (entity === 'projects') {
				const { name, ...extra } = body;
				this.createProject(name, extra);
			} else if (entity === 'tasks') this.addTask(body);
			else this.create(entity, body);
		} else {
			this.action(`${PATHS[entity]}/${row.id}/restore`, undefined, `restore "${rowTitle(row)}"`, entity);
		}
	}

	deletedItems(): Promise<DeletedItem[]> {
		return request('GET', '/api/deleted');
	}

	async restoreDeleted(item: DeletedItem) {
		this.absorb(item.entity, [await request('POST', `${PATHS[item.entity]}/${item.id}/restore`)]);
		await this.pull();
	}

	/** Queue a server action (move, promote, recurring, triage...). Optimistic change optional. */
	action(path: string, body: Record<string, unknown> | undefined, label: string, entity?: EntityName) {
		this.#enqueue([...this.outbox, { key: opKey(), method: 'POST', path, body, label, at: Date.now(), entity }]);
	}

	// ---- domain helpers -------------------------------------------------------------
	columnsOf(projectId: number): Column[] {
		return Object.values(this.data.columns)
			.filter((c) => c.project_id === projectId)
			.sort((a, b) => a.position - b.position || a.id - b.id);
	}

	statusForColumn(col: Column): TaskStatus {
		if (col.is_done) return 'done';
		const n = col.name.toLowerCase();
		if (n.includes('progress') || n.includes('doing')) return 'in_progress';
		if (n.includes('hold') || n.includes('blocked') || n.includes('wait')) return 'on_hold';
		return 'todo';
	}

	setTaskStatus(task: Task, status: TaskStatus) {
		const patch: Partial<Task> = { status, completed_at: status === 'done' ? nowIso() : null };
		if (task.project_id) {
			const col = this.columnsOf(task.project_id).find((c) => this.statusForColumn(c) === status);
			if (col) patch.column_id = col.id;
		}
		this.update('tasks', task.id, patch, `${status === 'done' ? 'complete' : 'update'} "${task.title}"`);
	}

	/** Save a card's checklist. When every item is ticked, the card goes to Done. */
	setChecklist(task: Task, checklist: ChecklistItem[]) {
		const patch: Partial<Task> = { checklist };
		if (checklist.length && checklist.every((c) => c.done) && task.status !== 'done') {
			patch.status = 'done';
			patch.completed_at = nowIso();
			if (task.project_id) {
				const col = this.columnsOf(task.project_id).find((c) => this.statusForColumn(c) === 'done');
				if (col) patch.column_id = col.id;
			}
			this.notify(`All subtasks ticked: "${task.title}" is done`);
		}
		this.update('tasks', task.id, patch, `update checklist of "${task.title}"`);
	}

	/** Put a task on today's to-do list (due today), or take it off again. */
	toggleToday(task: Task) {
		const today = localDate();
		const onToday = task.due_at?.slice(0, 10) === today;
		this.update('tasks', task.id, { due_at: onToday ? null : `${today}T00:00:00` }, `${onToday ? 'unschedule' : 'add to today'} "${task.title}"`);
		this.notify(onToday ? `Removed "${task.title}" from today` : `Added "${task.title}" to today`);
	}

	moveTask(task: Task, column: Column, position: number) {
		const status = this.statusForColumn(column);
		Object.assign(task, {
			column_id: column.id, project_id: column.project_id, position, status,
			completed_at: status === 'done' ? task.completed_at ?? nowIso() : null, _pending: true
		});
		this.#persistRow('tasks', task);
		this.action(`/api/tasks/${task.id}/move`, { column_id: column.id, position, version: task.version }, `move "${task.title}"`, 'tasks');
	}

	addTask(body: Partial<Task>, label?: string): Task {
		const send: Record<string, unknown> = { ...body };
		const col = body.column_id ? this.data.columns[body.column_id] : undefined;
		if (col) body = { ...body, status: this.statusForColumn(col), domain: 'project' };
		if (col && col.id < 0) {
			// placeholder column (project made offline): let the server pick by status
			delete send.column_id;
			send.status = this.statusForColumn(col);
		}
		return this.create('tasks', body, label ?? `add "${body.title}"`, send);
	}

	createProject(name: string, extra: Partial<Entities['projects']> = {}) {
		const p = this.create('projects', { name, ...extra }, `create project "${name}"`);
		// Columns are made by the server; show placeholders until the next sync.
		['TODO', 'In Progress', 'On Hold', 'Done'].forEach((n, i) => {
			const id = tempId();
			(this.data.columns as Record<number, Column>)[id] = {
				id, project_id: p.id, name: n, position: i, is_done: n === 'Done', version: 0, rev: 0,
				created_at: null, updated_at: null, deleted_at: null, _pending: true
			};
			this.#persistRow('columns', this.data.columns[id]);
		});
		return p;
	}

	recurringAction(ruleId: number, action: 'add' | 'done' | 'skip') {
		const rule = this.data.recurring[ruleId];
		if (!rule) return;
		rule._pending = true;
		// Hide the prompt now; the server computes the real next date on sync.
		const tomorrow = new Date(Date.now() + 86400000);
		rule.next_due = localDate(tomorrow);
		this.#persistRow('recurring', rule);
		this.action(`/api/recurring/${ruleId}/${action}?version=${rule.version}`, undefined, `${action} "${rule.title}"`);
	}

	promoteIdea(ideaId: number, body: Record<string, unknown>) {
		const idea = this.data.ideas[ideaId];
		if (!idea) return;
		idea.status = 'promoted';
		idea._pending = true;
		this.#persistRow('ideas', idea);
		this.action(`/api/ideas/${ideaId}/promote`, { ...body, version: idea.version }, `promote idea`);
	}

	approveTriage(itemId: number, proposed_type: string, payload: Record<string, unknown>) {
		const item = this.data.triage[itemId];
		if (!item) return;
		item.status = 'approved';
		item._pending = true;
		this.#persistRow('triage', item);
		this.action(`/api/triage/${itemId}/approve`, { proposed_type, payload, version: item.version }, `approve triage item`);
	}

	discardTriage(itemId: number) {
		const item = this.data.triage[itemId];
		if (!item) return;
		item.status = 'discarded';
		item._pending = true;
		this.#persistRow('triage', item);
		this.action(`/api/triage/${itemId}/discard?version=${item.version}`, undefined, `discard triage item`);
	}

	/**
	 * Run something that only the server can do (not through the outbox), then pull the result.
	 * Queued edits go first, so none is left with a stale version.
	 */
	async #onServer(path: string, body: Record<string, unknown> | undefined, offline: string): Promise<any> {
		for (let i = 0; i < 50 && this.outbox.length && this.online; i++) {
			await this.flush();
			if (this.outbox.length) await new Promise((r) => setTimeout(r, 100)); // another flush is running
		}
		if (this.outbox.length) throw new Error("Your other changes haven't synced yet. Try again once they have.");
		let res: any;
		try {
			res = await request('POST', path, body);
		} catch (e) {
			if (e instanceof HttpError) throw e;
			throw new Error(offline);
		}
		await this.pull();
		return res;
	}

	/** Make a project from a GitHub repository: README as its About page, open issues as cards. */
	async importGithub(repo: string, name = ''): Promise<{ project: Project; added: number }> {
		const res = await this.#onServer('/api/github/import', { repo, name }, 'Importing needs a connection to the server.');
		this.absorb('projects', [res.project]);
		return res;
	}

	/** Add open GitHub issues that have no card yet. `auto` is for opening the page (skipped if recent). */
	syncGithub(projectId: number, auto = false): Promise<{ added: number; checked: boolean; synced_at: string | null }> {
		return this.#onServer(`/api/projects/${projectId}/github/sync${auto ? '?auto=true' : ''}`, undefined, "Can't reach the server.");
	}

	search(q: string): Promise<SearchResults> {
		return request('GET', `/api/search?q=${encodeURIComponent(q)}`);
	}

	/** Tag changes touch many rows at once, so they run on the server. */
	async #tagRequest(action: 'rename' | 'delete' | 'color', body: Record<string, string>): Promise<any> {
		return this.#onServer(`/api/tags/${action}`, body, 'Changing a tag needs a connection to the server.');
	}

	renameTag(name: string, newName: string): Promise<{ changed: number }> {
		return this.#tagRequest('rename', { name, new_name: newName });
	}

	deleteTag(name: string): Promise<{ changed: number }> {
		return this.#tagRequest('delete', { name });
	}

	setTagColor(name: string, color: string): Promise<{ ok: boolean }> {
		return this.#tagRequest('color', { name, color });
	}

	/** Check for new mail, or with unread=true recheck every unread inbox message. */
	async scanInbox(
		unread = false
	): Promise<{ scanned: number; staged: number; rechecked?: number; claude_reviewed?: number; claude_failed?: number; claude_error?: string }> {
		const res = await request('POST', unread ? '/api/inbox/scan?unread=true' : '/api/inbox/scan');
		await this.pull();
		return res;
	}

	inboxStatus(): Promise<any> {
		return request('GET', '/api/inbox/status');
	}

	gmailDisconnect(): Promise<any> {
		return request('POST', '/api/gmail/disconnect');
	}

	systemInfo(): Promise<{ version: string; updater_configured: boolean }> {
		return request('GET', '/api/system');
	}

	systemUpdate(): Promise<{ ok: boolean }> {
		return request('POST', '/api/system/update');
	}
}

export function localDate(d = new Date()): string {
	const p = (n: number) => String(n).padStart(2, '0');
	return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

export const ws = new Workspace();
