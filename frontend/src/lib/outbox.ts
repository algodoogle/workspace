/** Pure helpers for the offline outbox (unit-tested). */
import type { OutboxOp } from './types';

const ID_KEY = /(^id$|_id$)/;

/** Replace temporary (negative) ids with real ones in an op's path and body. */
export function remapOp(op: OutboxOp, ids: Map<number, number>): OutboxOp {
	if (!ids.size) return op;
	const path = op.path.replace(/\/(-\d+)(?=\/|$|\?)/g, (m, raw: string) => {
		const real = ids.get(Number(raw));
		return real !== undefined ? `/${real}` : m;
	});
	let body = op.body;
	if (body) {
		body = { ...body };
		for (const [k, v] of Object.entries(body)) {
			if (ID_KEY.test(k) && typeof v === 'number' && v < 0 && ids.has(v)) body[k] = ids.get(v)!;
		}
		if (body.payload && typeof body.payload === 'object') {
			body.payload = { ...(body.payload as Record<string, unknown>) };
			for (const [k, v] of Object.entries(body.payload as Record<string, unknown>)) {
				if (ID_KEY.test(k) && typeof v === 'number' && v < 0 && ids.has(v))
					(body.payload as Record<string, unknown>)[k] = ids.get(v)!;
			}
		}
	}
	return { ...op, path, body };
}

/**
 * Queue a PATCH. If the row was created offline (its POST is still queued), fold the
 * change into that POST; if another PATCH for the row is queued, merge into it (keeping
 * its original base version). Otherwise append.
 *
 * `inFlightKey` is the op currently being sent. It can't be changed any more (its body is
 * already on the wire), so a change for the same row queues behind it with `afterKey`.
 */
export function enqueuePatch(outbox: OutboxOp[], op: OutboxOp, rowPath: string, tempId?: number, inFlightKey?: string | null): OutboxOp[] {
	if (tempId !== undefined) {
		const create = outbox.find((o) => o.method === 'POST' && o.tempId === tempId);
		if (create && create.key === inFlightKey) return [...outbox, { ...op, afterKey: create.key }];
		if (create) {
			const { version: _v, ...rest } = op.body ?? {};
			return outbox.map((o) => (o === create ? { ...o, body: { ...o.body, ...rest } } : o));
		}
	}
	const last = outbox[outbox.length - 1];
	if (last && last.method === 'PATCH' && last.path === rowPath) {
		if (last.key === inFlightKey) return [...outbox, { ...op, afterKey: last.key }];
		const { version: _v, ...rest } = op.body ?? {};
		return [...outbox.slice(0, -1), { ...last, body: { ...last.body, ...rest }, label: op.label }];
	}
	return [...outbox, op];
}

/** After `done` succeeded with `version`, ops queued behind it use that version as their base. */
export function rebaseAfter(outbox: OutboxOp[], doneKey: string, version: number): OutboxOp[] {
	return outbox.map((o) =>
		o.afterKey === doneKey ? { ...o, afterKey: undefined, body: o.body && 'version' in o.body ? { ...o.body, version } : o.body } : o
	);
}

/** Queue a DELETE. Deleting a row that only exists offline just drops its queued ops. */
export function enqueueDelete(outbox: OutboxOp[], op: OutboxOp, tempId?: number): OutboxOp[] {
	if (tempId !== undefined && outbox.some((o) => o.method === 'POST' && o.tempId === tempId)) {
		return outbox.filter((o) => o.tempId !== tempId && !o.path.includes(`/${tempId}`));
	}
	return [...outbox, op];
}

let seq = 0;
export function opKey(): string {
	seq = (seq + 1) % 1000;
	return `${Date.now()}-${seq}-${Math.random().toString(36).slice(2, 8)}`;
}

let lastTemp = 0;
export function tempId(): number {
	const t = -Date.now();
	lastTemp = t >= lastTemp ? lastTemp - 1 : t;
	return lastTemp;
}
