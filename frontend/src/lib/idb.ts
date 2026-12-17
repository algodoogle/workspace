/** Tiny IndexedDB wrapper: one object store per entity, plus outbox and meta. */
import { ENTITY_NAMES, type EntityName, type OutboxOp, type Row } from './types';

const DB_NAME = 'workspace';
const DB_VERSION = 1;
let dbp: Promise<IDBDatabase> | null = null;

function open(): Promise<IDBDatabase> {
	if (dbp) return dbp;
	dbp = new Promise((resolve, reject) => {
		const req = indexedDB.open(DB_NAME, DB_VERSION);
		req.onupgradeneeded = () => {
			const db = req.result;
			for (const name of ENTITY_NAMES) if (!db.objectStoreNames.contains(name)) db.createObjectStore(name, { keyPath: 'id' });
			if (!db.objectStoreNames.contains('outbox')) db.createObjectStore('outbox', { keyPath: 'key' });
			if (!db.objectStoreNames.contains('meta')) db.createObjectStore('meta');
		};
		req.onsuccess = () => resolve(req.result);
		req.onerror = () => reject(req.error);
	});
	return dbp;
}

function done(tx: IDBTransaction): Promise<void> {
	return new Promise((resolve, reject) => {
		tx.oncomplete = () => resolve();
		tx.onerror = () => reject(tx.error);
		tx.onabort = () => reject(tx.error);
	});
}

function all<T>(store: IDBObjectStore): Promise<T[]> {
	return new Promise((resolve, reject) => {
		const req = store.getAll();
		req.onsuccess = () => resolve(req.result as T[]);
		req.onerror = () => reject(req.error);
	});
}

export const available = typeof indexedDB !== 'undefined';

export async function loadAll(): Promise<{ rows: Record<EntityName, Row[]>; outbox: OutboxOp[]; rev: number }> {
	const db = await open();
	const tx = db.transaction([...ENTITY_NAMES, 'outbox', 'meta'], 'readonly');
	const rows = {} as Record<EntityName, Row[]>;
	for (const name of ENTITY_NAMES) rows[name] = await all<Row>(tx.objectStore(name));
	const outbox = (await all<OutboxOp>(tx.objectStore('outbox'))).sort((a, b) => a.at - b.at);
	const rev = await new Promise<number>((resolve) => {
		const r = tx.objectStore('meta').get('rev');
		r.onsuccess = () => resolve(Number(r.result ?? 0));
		r.onerror = () => resolve(0);
	});
	return { rows, outbox, rev };
}

export async function putRows(entity: EntityName, rows: Row[], remove: number[] = []): Promise<void> {
	if (!rows.length && !remove.length) return;
	const db = await open();
	const tx = db.transaction(entity, 'readwrite');
	const st = tx.objectStore(entity);
	for (const r of rows) st.put(JSON.parse(JSON.stringify(r)));
	for (const id of remove) st.delete(id);
	await done(tx);
}

export async function setRev(rev: number): Promise<void> {
	const db = await open();
	const tx = db.transaction('meta', 'readwrite');
	tx.objectStore('meta').put(rev, 'rev');
	await done(tx);
}

export async function saveOutbox(ops: OutboxOp[]): Promise<void> {
	const db = await open();
	const tx = db.transaction('outbox', 'readwrite');
	const st = tx.objectStore('outbox');
	st.clear();
	for (const op of ops) st.put(JSON.parse(JSON.stringify(op)));
	await done(tx);
}

export async function clearAll(): Promise<void> {
	const db = await open();
	const tx = db.transaction([...ENTITY_NAMES, 'outbox', 'meta'], 'readwrite');
	for (const name of [...ENTITY_NAMES, 'outbox', 'meta']) tx.objectStore(name).clear();
	await done(tx);
}
