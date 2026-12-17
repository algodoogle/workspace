/** Pure view derivations over the local store (work offline; unit-tested). */
import type { Idea, Job, Priority, Project, Recurring, Task, Triage } from './types';

export const PRIO: Record<Priority, number> = { urgent: 0, high: 1, normal: 2, low: 3 };

const byPrio = (a: { priority: Priority }, b: { priority: Priority }) => PRIO[a.priority] - PRIO[b.priority];

export function lifeTasks(tasks: Task[]): Task[] {
	return tasks
		.filter((t) => t.project_id === null && t.domain === 'life' && t.status !== 'done')
		.sort((a, b) => (a.due_at ?? '9999').localeCompare(b.due_at ?? '9999') || byPrio(a, b) || a.position - b.position);
}

export function jobTasks(tasks: Task[]): Task[] {
	return tasks
		.filter((t) => t.project_id === null && t.domain === 'job' && t.status !== 'done')
		.sort((a, b) => (a.due_at ?? '9999').localeCompare(b.due_at ?? '9999') || byPrio(a, b));
}

export function sortedProjects(projects: Project[]): Project[] {
	const st = { active: 0, on_hold: 1, done: 2 };
	return [...projects].sort((a, b) => st[a.status] - st[b.status] || byPrio(a, b) || a.position - b.position || a.id - b.id);
}

export function projectCounts(tasks: Task[], projectId: number) {
	let open = 0,
		done = 0;
	for (const t of tasks) if (t.project_id === projectId) t.status === 'done' ? done++ : open++;
	return { open, done };
}

export interface TodayView {
	tasks: (Task & { overdue: boolean })[];
	recurring: Recurring[];
	jobs: Job[];
	done: Task[];
}

/** Undated life chores + anything dated today/overdue + due recurring prompts. */
export function todayView(tasks: Task[], recurring: Recurring[], jobs: Job[], today: string, startOfTodayUtc: string): TodayView {
	const tomorrow = nextDay(today);
	const open = tasks.filter(
		(t) =>
			t.status !== 'done' &&
			((t.project_id === null && t.domain === 'life' && !t.due_at) || (t.due_at !== null && t.due_at < tomorrow))
	);
	open.sort(
		(a, b) =>
			Number(a.due_at === null) - Number(b.due_at === null) ||
			(a.due_at ?? '').localeCompare(b.due_at ?? '') ||
			byPrio(a, b) ||
			a.position - b.position
	);
	return {
		tasks: open.map((t) => ({ ...t, overdue: !!t.due_at && t.due_at < today })),
		recurring: recurring.filter((r) => r.active && r.next_due <= today).sort((a, b) => a.next_due.localeCompare(b.next_due)),
		jobs: jobs.filter((j) => j.stage !== 'closed' && j.next_action_at !== null && j.next_action_at < tomorrow),
		done: tasks.filter((t) => t.status === 'done' && t.completed_at !== null && t.completed_at >= startOfTodayUtc)
	};
}

export interface HomeToday extends TodayView {
	/** Board subtasks currently in an In Progress column. */
	inProgress: Task[];
	/** Open job-search tasks that aren't already due today. */
	jobTasks: Task[];
}

/** Home column 1: today's queue, plus board work in progress and open job-search tasks. */
export function homeToday(tasks: Task[], recurring: Recurring[], jobs: Job[], today: string, startOfTodayUtc: string): HomeToday {
	const base = todayView(tasks, recurring, jobs, today, startOfTodayUtc);
	const shown = new Set(base.tasks.map((t) => t.id));
	return {
		...base,
		inProgress: tasks.filter((t) => t.project_id !== null && t.status === 'in_progress' && !shown.has(t.id)).sort(byPrio),
		jobTasks: jobTasks(tasks).filter((t) => !shown.has(t.id))
	};
}

export function nextDay(day: string): string {
	const d = new Date(`${day}T12:00:00`);
	d.setDate(d.getDate() + 1);
	const p = (n: number) => String(n).padStart(2, '0');
	return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

export function pendingTriage(items: Triage[]): Triage[] {
	return items.filter((t) => t.status === 'pending').sort((a, b) => b.id - a.id);
}

export function openIdeas(ideas: Idea[], projectId: number | null): Idea[] {
	return ideas.filter((i) => i.project_id === projectId && i.status === 'open').sort((a, b) => b.id - a.id);
}

/** Human labels for recurrence rules: "monthly", "every 2 weeks". */
export function recurrenceLabel(r: Pick<Recurring, 'freq' | 'interval'>): string {
	const unit = { daily: 'day', weekly: 'week', monthly: 'month', yearly: 'year' }[r.freq];
	return r.interval === 1 ? r.freq : `every ${r.interval} ${unit}s`;
}

/** "14:00", "Tue 22 Dec", "Tue 22 Dec 14:00" for a naive local datetime string. */
export function formatDue(due: string | null, today: string): string {
	if (!due) return '';
	const [d, t] = due.split('T');
	const time = t && t.slice(0, 5) !== '00:00' ? t.slice(0, 5) : '';
	if (d === today) return time || 'today';
	const date = new Date(`${d}T12:00:00`);
	const label = date.toLocaleDateString(undefined, { weekday: 'short', day: '2-digit', month: 'short' });
	return time ? `${label} ${time}` : label;
}

export function tagDomain(tag: string): 'job' | 'project' | 'life' | 'idea' | 'muted' | null {
	const t = tag.toLowerCase();
	if (['job', 'interview', 'recruiter', 'offer', 'application'].includes(t)) return 'job';
	if (['errand', 'chore', 'appointment', 'bill', 'admin', 'home', 'shops'].includes(t)) return 'life';
	if (['idea', 'note', 'notes'].includes(t)) return 'idea';
	if (['closed', 'done', 'archived'].includes(t)) return 'muted';
	if (['python', 'godot', 'lua', 'rust', 'js', 'ts', 'web', 'vr', 'bot', 'factorio', 'svelte'].includes(t)) return 'project';
	return null;
}

export function parseTags(text: string): { text: string; tags: string[] } {
	const tags: string[] = [];
	const clean = text
		.replace(/(^|\s)#([\w-]+)/g, (_m, sp: string, tag: string) => {
			tags.push(tag.toLowerCase());
			return sp;
		})
		.replace(/\s+/g, ' ')
		.trim();
	return { text: clean, tags };
}

/** Every tag used so far (deleted rows aside), most used first, then A–Z. Feeds the tag dropdown. */
export function knownTags(...groups: { tags?: string[]; deleted_at?: string | null }[][]): string[] {
	const counts = new Map<string, number>();
	for (const rows of groups)
		for (const r of rows) {
			if (r.deleted_at) continue;
			for (const raw of r.tags ?? []) {
				const t = raw.replace(/^#/, '').trim().toLowerCase();
				if (t) counts.set(t, (counts.get(t) ?? 0) + 1);
			}
		}
	return [...counts].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([t]) => t);
}

/** Dropdown choices for a space-separated tag field: known tags not already in it, matching the word being typed. */
export function tagSuggestions(value: string, known: string[]): string[] {
	const words = value.split(/[\s,]+/).map((w) => w.replace(/^#/, '').toLowerCase());
	const typing = /[\s,]$/.test(value) || !value ? '' : (words.pop() ?? '');
	const have = new Set(words.filter(Boolean));
	return known.filter((t) => !have.has(t) && t !== typing && t.startsWith(typing));
}
