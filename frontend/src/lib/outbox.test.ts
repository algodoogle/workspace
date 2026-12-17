import { describe, expect, it } from 'vitest';
import { enqueueDelete, enqueuePatch, rebaseAfter, remapOp } from './outbox';
import type { OutboxOp } from './types';

const op = (o: Partial<OutboxOp>): OutboxOp => ({ key: 'k', method: 'POST', path: '/api/tasks', label: 'x', at: 0, ...o });

describe('remapOp', () => {
	it('replaces temp ids in paths and *_id body fields', () => {
		const ids = new Map([[-5, 42]]);
		const out = remapOp(op({ path: '/api/tasks/-5/move', body: { column_id: -5, title: 'a', position: -5 } }), ids);
		expect(out.path).toBe('/api/tasks/42/move');
		expect(out.body).toEqual({ column_id: 42, title: 'a', position: -5 });
	});
	it('leaves unknown ids alone', () => {
		const out = remapOp(op({ path: '/api/tasks/-7' }), new Map([[-5, 1]]));
		expect(out.path).toBe('/api/tasks/-7');
	});
	it('remaps triage payload ids', () => {
		const out = remapOp(op({ body: { payload: { project_id: -3 } } }), new Map([[-3, 9]]));
		expect(out.body?.payload).toEqual({ project_id: 9 });
	});
});

describe('enqueuePatch', () => {
	it('folds edits into a queued create', () => {
		const q = [op({ tempId: -1, body: { title: 'a' } })];
		const out = enqueuePatch(q, op({ method: 'PATCH', path: '/api/tasks/-1', body: { title: 'b', version: 1 } }), '/api/tasks/-1', -1);
		expect(out).toHaveLength(1);
		expect(out[0].body).toEqual({ title: 'b' });
	});
	it('coalesces consecutive patches keeping the first base version', () => {
		const q = [op({ method: 'PATCH', path: '/api/tasks/3', body: { title: 'a', version: 4 } })];
		const out = enqueuePatch(q, op({ method: 'PATCH', path: '/api/tasks/3', body: { priority: 'high', version: 5 } }), '/api/tasks/3');
		expect(out).toHaveLength(1);
		expect(out[0].body).toEqual({ title: 'a', priority: 'high', version: 4 });
	});
});

describe('in-flight ops', () => {
	it('never merges into the op being sent; queues behind it and rebases on its version', () => {
		const sending = op({ key: 's', method: 'PATCH', path: '/api/tasks/3', body: { title: 'a', version: 4 } });
		const out = enqueuePatch([sending], op({ key: 'n', method: 'PATCH', path: '/api/tasks/3', body: { checklist: [], version: 4 } }), '/api/tasks/3', undefined, 's');
		expect(out).toHaveLength(2);
		expect(out[0].body).toEqual({ title: 'a', version: 4 });
		expect(out[1].afterKey).toBe('s');
		const rebased = rebaseAfter(out.slice(1), 's', 5);
		expect(rebased[0].body).toEqual({ checklist: [], version: 5 });
		expect(rebased[0].afterKey).toBeUndefined();
	});
	it('does not fold into a create that is being sent', () => {
		const create = op({ key: 'c', tempId: -1, body: { title: 'a' } });
		const out = enqueuePatch([create], op({ key: 'p', method: 'PATCH', path: '/api/tasks/-1', body: { title: 'b', version: 0 } }), '/api/tasks/-1', -1, 'c');
		expect(out).toHaveLength(2);
		expect(out[0].body).toEqual({ title: 'a' });
	});
});

describe('enqueueDelete', () => {
	it('drops ops of a row that never reached the server', () => {
		const q = [op({ tempId: -2 }), op({ method: 'PATCH', path: '/api/tasks/-2' }), op({ path: '/api/ideas' })];
		const out = enqueueDelete(q, op({ method: 'DELETE', path: '/api/tasks/-2' }), -2);
		expect(out.map((o) => o.path)).toEqual(['/api/ideas']);
	});
});
