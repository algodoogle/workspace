import { describe, expect, it } from 'vitest';
import type { Recurring, Task } from './types';
import { formatDue, groupByTag, groupByTime, homeToday, knownTags, nextDay, parseGithubRepo, parseTags, tagSuggestions, todayView, todoList } from './views';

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
	it('parseGithubRepo reads the usual link forms', () => {
		for (const link of ['Me/App', 'https://github.com/Me/App/issues?q=1', 'git@github.com:Me/App.git', ' github.com/Me/App/ '])
			expect(parseGithubRepo(link)).toBe('Me/App');
		for (const link of ['', 'App', 'https://gitlab.com/Me/App', 'Me/..']) expect(parseGithubRepo(link)).toBeNull();
	});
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

describe('to-do groups', () => {
	const today = '2026-12-17';
	const ids = (groups: { key: string; tasks: Task[] }[]) => Object.fromEntries(groups.map((g) => [g.key, g.tasks.map((t) => t.id)]));

	it('lists open to-dos, job tasks and dated board cards', () => {
		const tasks = [
			task({ id: 1 }),
			task({ id: 2, status: 'done' }),
			task({ id: 3, domain: 'job' }),
			task({ id: 4, domain: 'project', project_id: 5 }),
			task({ id: 5, domain: 'project', project_id: 5, due_at: '2026-12-18T00:00:00' })
		];
		expect(todoList(tasks, today).map((t) => t.id)).toEqual([5, 1, 3]);
	});
	it('splits by time at 7 and 30 days, with overdue in today and undated in all other', () => {
		const due = (id: number, d: string | null) => task({ id, due_at: d && `${d}T23:30:00` });
		const list = todoList(
			[due(1, '2026-12-01'), due(2, today), due(3, '2026-12-18'), due(4, '2026-12-24'), due(5, '2026-12-25'), due(6, '2027-01-16'), due(7, '2027-01-17'), due(8, null)],
			today
		);
		expect(ids(groupByTime(list, today))).toEqual({ today: [1, 2], week: [3, 4], month: [5, 6], other: [7, 8] });
		expect(list[0].overdue).toBe(true);
	});
	it('groups by tag A–Z, repeats multi-tag tasks, puts untagged last', () => {
		const list = todoList([task({ id: 1, tags: ['shops', 'Errand'] }), task({ id: 2 }), task({ id: 3, tags: ['errand'] })], today);
		const groups = groupByTag(list);
		expect(groups.map((g) => g.label)).toEqual(['#errand', '#shops', 'No tag']);
		expect(ids(groups)).toEqual({ errand: [1, 3], shops: [1], '': [2] });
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
