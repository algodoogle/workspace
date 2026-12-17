/** Shared helpers for turning a triage item (email or Claude proposal) into a real row. */
import type { TriageType } from './types';

export const TRIAGE_TYPES: { key: TriageType; label: string }[] = [
	{ key: 'life_task', label: 'To-do' },
	{ key: 'project_task', label: 'Board subtask' },
	{ key: 'job_task', label: 'Job task' },
	{ key: 'job', label: 'Job (pipeline)' },
	{ key: 'idea', label: 'Idea' },
	{ key: 'project', label: 'New project' }
];

/** The payload field that holds the item's headline for each type. */
export const titleKey = (t: TriageType) => (t === 'job' ? 'company' : t === 'project' ? 'name' : t === 'idea' ? 'body_md' : 'title');

/** Reshape a payload when the user changes what the item should become. */
export function retypePayload(p: Record<string, any>, type: TriageType, defaultProjectId: number | null): Record<string, any> {
	const title = p.title ?? p.company ?? p.name ?? p.body_md ?? '';
	const desc = p.description_md ?? p.notes_md ?? '';
	if (type === 'job') return { company: p.company ?? title, role: p.role ?? '', url: p.url ?? '', stage: p.stage ?? 'new', notes_md: desc, tags: ['job'] };
	if (type === 'idea') return { body_md: `${title}\n\n${desc}`.trim(), tags: p.tags ?? [] };
	if (type === 'project') return { name: title, description_md: desc, tags: p.tags ?? [] };
	return {
		title,
		description_md: desc,
		priority: p.priority ?? 'normal',
		tags: p.tags ?? [],
		due_at: p.due_at ?? null,
		url: p.url ?? '',
		...(type === 'project_task' ? { project_id: p.project_id ?? defaultProjectId } : {})
	};
}

/** Clean a payload before approval. Returns an error message instead when it can't be approved yet. */
export function approvalPayload(type: TriageType, payload: Record<string, any>): Record<string, any> | string {
	if (type === 'project_task' && !payload.project_id) return 'Pick a project for the subtask';
	const out = { ...payload };
	if (typeof out.tags === 'string') out.tags = out.tags.split(/\s+/).filter(Boolean);
	if (out.due_at === '') out.due_at = null;
	return out;
}
