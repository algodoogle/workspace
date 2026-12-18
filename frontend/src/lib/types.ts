export type Priority = 'low' | 'normal' | 'high' | 'urgent';
export type TaskStatus = 'todo' | 'in_progress' | 'on_hold' | 'done';
export type Domain = 'life' | 'project' | 'job';
export type JobStage = 'new' | 'applied' | 'interview' | 'followup' | 'closed';
export type TriageType = 'life_task' | 'project_task' | 'job' | 'job_task' | 'idea' | 'project';

export interface Row {
	id: number;
	created_at: string | null;
	updated_at: string | null;
	version: number;
	rev: number;
	deleted_at: string | null;
	/** client-only: true while a local change waits in the outbox */
	_pending?: boolean;
}

export interface Project extends Row {
	name: string;
	description_md: string;
	status: 'active' | 'on_hold' | 'done';
	priority: Priority;
	next_action: string;
	tags: string[];
	url: string;
	position: number;
	/** "owner/name", or "" when the project has no repository */
	github_repo: string;
	/** Add new open issues when the project page is opened. */
	github_sync: boolean;
}

export interface Column extends Row {
	project_id: number;
	name: string;
	position: number;
	is_done: boolean;
}

export interface Task extends Row {
	title: string;
	description_md: string;
	status: TaskStatus;
	priority: Priority;
	tags: string[];
	due_at: string | null;
	url: string;
	domain: Domain;
	project_id: number | null;
	column_id: number | null;
	position: number;
	recurrence_id: number | null;
	job_id: number | null;
	origin: 'user' | 'claude' | 'inbox';
	completed_at: string | null;
	/** Tick-box subtasks. Ticking the last one moves a board card to Done. */
	checklist: ChecklistItem[];
	/** The GitHub issue this card came from: "owner/name#12". Set by the server. */
	github_ref?: string | null;
}

export interface ChecklistItem {
	text: string;
	done: boolean;
}

export interface Job extends Row {
	company: string;
	role: string;
	url: string;
	stage: JobStage;
	priority: Priority;
	next_action: string;
	next_action_at: string | null;
	applied_at: string | null;
	contact: string;
	notes_md: string;
	tags: string[];
	position: number;
}

export interface Recurring extends Row {
	title: string;
	description_md: string;
	domain: Domain;
	priority: Priority;
	tags: string[];
	project_id: number | null;
	freq: 'daily' | 'weekly' | 'monthly' | 'yearly';
	interval: number;
	anchor_date: string;
	next_due: string;
	last_done_at: string | null;
	active: boolean;
}

export interface Idea extends Row {
	body_md: string;
	tags: string[];
	project_id: number | null;
	status: 'open' | 'promoted' | 'archived';
	origin: 'user' | 'claude' | 'inbox';
	promoted_to_type: string | null;
	promoted_to_id: number | null;
}

export interface Triage extends Row {
	source: 'email' | 'claude';
	source_ref: string | null;
	proposed_type: TriageType;
	payload: Record<string, unknown>;
	status: 'pending' | 'approved' | 'discarded';
	reason: string;
	snippet: string;
	received_at: string | null;
	resolved_type: string | null;
	resolved_id: number | null;
}

export interface Entities {
	projects: Project;
	columns: Column;
	tasks: Task;
	jobs: Job;
	recurring: Recurring;
	ideas: Idea;
	triage: Triage;
}
export type EntityName = keyof Entities;
export const ENTITY_NAMES: EntityName[] = ['projects', 'columns', 'tasks', 'jobs', 'recurring', 'ideas', 'triage'];

/** A soft-deleted row, as listed by /api/deleted. */
export interface DeletedItem {
	entity: EntityName;
	id: number;
	title: string;
	project: string | null;
	deleted_at: string;
}

export interface SearchResults {
	projects: Project[];
	tasks: Task[];
	jobs: Job[];
	ideas: Idea[];
}

/** A queued write. Replayed in order when online. */
export interface OutboxOp {
	key: string;
	method: 'POST' | 'PATCH' | 'DELETE';
	path: string;
	body?: Record<string, unknown>;
	entity?: EntityName;
	/** temporary negative id of a row created offline */
	tempId?: number;
	/** Queued behind this op (same row, already being sent): take its result's version as the base. */
	afterKey?: string;
	label: string;
	at: number;
}

export interface ConflictInfo {
	op: OutboxOp;
	current: Row | null;
	message: string;
	entity?: EntityName;
}

export const STAGES: { key: JobStage; label: string }[] = [
	{ key: 'new', label: 'New' },
	{ key: 'applied', label: 'Applied' },
	{ key: 'interview', label: 'Interviews' },
	{ key: 'followup', label: 'Follow-ups' },
	{ key: 'closed', label: 'Closed' }
];
