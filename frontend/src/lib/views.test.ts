import { describe, expect, it } from 'vitest';
import type { Recurring, Task } from './types';
import { formatDue, homeToday, knownTags, nextDay, parseTags, tagSuggestions, todayView } from './views';

const task = (o: Partial<Task>): Task =>
	({
		id: 1, title: 't', description_md: '', status: 'todo', priority: 'normal', tags: [], due_at: null, url: '',
		domain: 'life', project_id: null, column_id: null, position: 0, recurrence_id: null, job_id: null,
		origin: 'user', completed_at: null, version: 1, rev: 1, created_at: null, updated_at: null, deleted_at: null, ...o
	}) as Task;

describe('todayView', () => {
	it('includes undated chores, today and overdue; excludes future and project backlog', () => {
		const tasks = [
			task({ id: 1, title: 'laundry' }),
			task({ id: 2, title: 'dentist', due_at: '2026-12-20T10:00:00' }),
			task({ id: 3, title: 'form', due_at: '2026-12-15T09:00:00' }),
			task({ id: 4, title: 'call', due_at: '2026-12-17T15:00:00' }),
			task({ id: 5, title: 'refactor', domain: 'project', project_id: 9 })
		];
		const v = todayView(tasks, [], [], '2026-12-17', '2026-12-17T00:00:00');
		expect(v.tasks.map((t) => t.title)).toEqual(['form', 'call', 'laundry']);
		expect(v.tasks[0].overdue).toBe(true);
	});
	it('shows due recurring rules only', () => {
		const r = (id: number, next_due: string) => ({ id, next_due, active: true }) as Recurring;
		const v = todayView([], [r(1, '2026-12-17'), r(2, '2026-12-18'), r(3, '2026-11-01')], [], '2026-12-17', '');
		expect(v.recurring.map((x) => x.id)).toEqual([3, 1]);
	});
});

describe('helpers', () => {
	it('nextDay crosses month ends', () => expect(nextDay('2026-12-31')).toBe('2027-01-01'));
	it('formatDue shows time for today', () => expect(formatDue('2026-12-17T14:00:00', '2026-12-17')).toBe('14:00'));
	it('parseTags pulls #tags out', () => {
		expect(parseTags('go to shops #errand #Home')).toEqual({ text: 'go to shops', tags: ['errand', 'home'] });
	});
});

describe('homeToday', () => {
	it('adds in-progress board work and open job tasks without repeating due ones', () => {
		const tasks = [
			task({ id: 1, title: 'chore' }),
			task({ id: 2, domain: 'project', project_id: 5, status: 'in_progress' }),
			task({ id: 3, domain: 'project', project_id: 5, status: 'todo' }),
			task({ id: 4, domain: 'job' }),
			task({ id: 5, domain: 'job', due_at: '2026-12-17T09:00:00' }),
			task({ id: 6, domain: 'project', project_id: 5, status: 'in_progress', due_at: '2026-12-17T10:00:00' })
		];
		const v = homeToday(tasks, [], [], '2026-12-17', '2026-12-17T00:00:00');
		expect(v.tasks.map((t) => t.id).sort()).toEqual([1, 5, 6]);
		expect(v.inProgress.map((t) => t.id)).toEqual([2]);
		expect(v.jobTasks.map((t) => t.id)).toEqual([4]);
	});
});

describe('tag dropdown', () => {
	it('ranks used tags by count and skips deleted rows', () => {
		const tasks = [task({ tags: ['errand', 'Shops'] }), task({ tags: ['errand'] }), task({ tags: ['gone'], deleted_at: '2026-12-01' })];
		expect(knownTags(tasks, [{ tags: ['#python'] }])).toEqual(['errand', 'python', 'shops']);
	});
	it('suggests unused tags matching the word being typed', () => {
		const known = ['errand', 'python', 'shops', 'portfolio'];
		expect(tagSuggestions('', known)).toEqual(known);
		expect(tagSuggestions('errand ', known)).toEqual(['python', 'shops', 'portfolio']);
		expect(tagSuggestions('errand p', known)).toEqual(['python', 'portfolio']);
		expect(tagSuggestions('#sho', known)).toEqual(['shops']);
		expect(tagSuggestions('shops', known)).toEqual([]);
	});
});
