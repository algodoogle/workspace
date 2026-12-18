<script lang="ts">
	import { dndzone, type DndEvent } from 'svelte-dnd-action';
	import { localDate, ws } from '#lib/store.svelte.ts';
	import type { Column, Task } from '#lib/types.ts';
	import { formatDue, parseTags } from '#lib/views.ts';
	import KeyButton from './KeyButton.svelte';
	import TagChip from './TagChip.svelte';

	interface Props {
		projectId: number;
		onopen: (t: Task) => void;
	}
	let { projectId, onopen }: Props = $props();
	const today = localDate();

	const columns = $derived(ws.columnsOf(projectId));
	const storeItems = $derived.by(() => {
		const map: Record<number, Task[]> = {};
		for (const c of columns) map[c.id] = [];
		for (const t of Object.values(ws.data.tasks)) {
			if (t.project_id === projectId && t.column_id !== null && map[t.column_id]) map[t.column_id].push(t);
		}
		for (const list of Object.values(map)) list.sort((a, b) => a.position - b.position || a.id - b.id);
		return map;
	});

	// Local copy while dragging (the dnd library inserts a shadow item).
	let dragItems = $state<Record<number, Task[]> | null>(null);
	const items = $derived(dragItems ?? storeItems);

	let adding = $state<Record<number, string>>({});
	let editingCol = $state<number | null>(null);
	let colName = $state('');

	function consider(colId: number, e: CustomEvent<DndEvent<Task>>) {
		dragItems = { ...(dragItems ?? storeItems), [colId]: e.detail.items };
	}

	function finalize(col: Column, e: CustomEvent<DndEvent<Task>>) {
		const list = e.detail.items;
		const movedId = Number(e.detail.info.id);
		const idx = list.findIndex((t) => t.id === movedId);
		if (idx >= 0) {
			const task = ws.data.tasks[movedId];
			const prev = list[idx - 1]?.position;
			const next = list[idx + 1]?.position;
			const pos = prev === undefined && next === undefined ? 1 : prev === undefined ? next! - 1 : next === undefined ? prev + 1 : (prev + next) / 2;
			if (task && (task.column_id !== col.id || task.position !== pos)) ws.moveTask(task, col, pos);
		}
		const next = { ...(dragItems ?? storeItems), [col.id]: list };
		// Clear the drag copy once both source and target zones have finalized.
		dragItems = next;
		queueMicrotask(() => (dragItems = null));
	}

	function addCard(col: Column) {
		const raw = (adding[col.id] ?? '').trim();
		if (!raw) return;
		const { text, tags } = parseTags(raw);
		const last = items[col.id]?.at(-1)?.position ?? 0;
		ws.addTask({ title: text || raw, tags, project_id: projectId, column_id: col.id, position: last + 1, domain: 'project' });
		adding[col.id] = '';
	}

	function addColumn() {
		const name = prompt('Column name');
		if (!name?.trim()) return;
		const last = columns.at(-1)?.position ?? 0;
		ws.create('columns', { project_id: projectId, name: name.trim(), position: last + 1, is_done: false }, `add column "${name}"`);
	}

	function renameColumn(col: Column) {
		if (colName.trim() && colName.trim() !== col.name) ws.update('columns', col.id, { name: colName.trim() }, 'rename column');
		editingCol = null;
	}

	function moveColumn(col: Column, dir: -1 | 1) {
		const i = columns.indexOf(col);
		const other = columns[i + dir];
		if (!other) return;
		const [a, b] = [col.position, other.position === col.position ? other.position + dir : other.position];
		ws.update('columns', col.id, { position: b }, 'reorder columns');
		ws.update('columns', other.id, { position: a }, 'reorder columns');
	}

	function deleteColumn(col: Column) {
		if ((items[col.id] ?? []).length) {
			ws.notify('Move or delete the cards in this column first', 'warn');
			return;
		}
		if (confirm(`Delete column "${col.name}"?`)) ws.remove('columns', col.id, 'delete column');
	}

	function tick(task: Task, i: number) {
		const list = (task.checklist ?? []).map((c, j) => (j === i ? { ...c, done: !c.done } : { ...c }));
		ws.setChecklist(task, list);
	}

	const tone = (col: Column) => (col.is_done ? 'done' : ws.statusForColumn(col));
</script>

<div class="board">
	{#each columns as col (col.id)}
		<section class="column enclosure {tone(col)}">
			<header>
				<span class="lamp"></span>
				{#if editingCol === col.id}
					<!-- svelte-ignore a11y_autofocus -->
					<input
						class="rename"
						bind:value={colName}
						autofocus
						onblur={() => renameColumn(col)}
						onkeydown={(e) => e.key === 'Enter' && renameColumn(col)}
					/>
				{:else}
					<button class="colname" ondblclick={() => ((editingCol = col.id), (colName = col.name))} title="Double-click to rename">
						{col.name}
					</button>
				{/if}
				<span class="count num">{(items[col.id] ?? []).length}</span>
				<span class="spacer"></span>
				<details class="menu">
					<summary aria-label="Column options">⋯</summary>
					<div class="menu-body">
						<button onclick={() => ((editingCol = col.id), (colName = col.name))}>Rename</button>
						<button onclick={() => moveColumn(col, -1)}>Move left</button>
						<button onclick={() => moveColumn(col, 1)}>Move right</button>
						<button onclick={() => ws.update('columns', col.id, { is_done: !col.is_done }, 'toggle done column')}>
							{col.is_done ? 'Unmark done column' : 'Mark as done column'}
						</button>
						<button class="danger" onclick={() => deleteColumn(col)}>Delete</button>
					</div>
				</details>
			</header>
			<ul
				class="cards"
				use:dndzone={{ items: items[col.id] ?? [], flipDurationMs: 120, type: 'card', dropTargetStyle: {} }}
				onconsider={(e) => consider(col.id, e)}
				onfinalize={(e) => finalize(col, e)}
			>
				{#each items[col.id] ?? [] as task (task.id)}
					{@const checks = task.checklist ?? []}
					{@const onToday = task.due_at?.slice(0, 10) === today}
					<li class="card prio-{task.priority}" class:pending={task._pending}>
						<button class="card-btn" onclick={() => onopen(task)}>
							<span class="card-title">{task.title}</span>
							<span class="card-meta">
								<span class="num dim">#{task.id > 0 ? task.id : '…'}</span>
								{#if checks.length}
									<span class="num progress" class:full={checks.every((c) => c.done)} title="Subtasks done">
										☑ {checks.filter((c) => c.done).length}/{checks.length}
									</span>
								{/if}
								{#if task.origin === 'claude'}<span class="cc">CC</span>{/if}
								{#if task.description_md}<span class="dim" title="Has notes">¶</span>{/if}
								{#if task.due_at}<span class="num due">{formatDue(task.due_at, today)}</span>{/if}
							</span>
						</button>
						{#if task.tags.length}
							<div class="tags">{#each task.tags as tag (tag)}<TagChip {tag} />{/each}</div>
						{/if}
						{#if checks.length}
							<ul class="checks">
								{#each checks as c, i (i)}
									<li>
										<label class:ticked={c.done}>
											<input type="checkbox" checked={c.done} onchange={() => tick(task, i)} />
											<span>{c.text}</span>
										</label>
									</li>
								{/each}
							</ul>
						{/if}
						{#if !col.is_done && task.status !== 'done'}
							<div class="card-actions">
								<button
									class="today"
									class:on={onToday}
									onclick={() => ws.toggleToday(task)}
									title={onToday ? 'On today’s to-do list. Click to take it off.' : 'Add to today’s to-do list'}
								>
									{onToday ? '✓ Today' : '+ Today'}
								</button>
							</div>
						{/if}
					</li>
				{/each}
			</ul>
			<form class="add" onsubmit={(e) => (e.preventDefault(), addCard(col))}>
				<input type="text" placeholder="+ card  #tag" bind:value={adding[col.id]} />
			</form>
		</section>
	{/each}
	<div class="addcol">
		<KeyButton size="sm" onclick={addColumn}>+ Column</KeyButton>
	</div>
</div>

<style>
	.board {
		display: grid;
		grid-auto-flow: column;
		grid-auto-columns: minmax(250px, 1fr);
		gap: 10px;
		overflow-x: auto;
		padding-bottom: 8px;
		align-items: start;
	}
	.column {
		display: flex;
		flex-direction: column;
		min-height: 200px;
	}
	.lamp {
		width: 6px;
		height: 6px;
		background: var(--c-project);
	}
	.in_progress .lamp {
		background: var(--orange);
		box-shadow: 0 0 6px var(--orange);
	}
	.on_hold .lamp,
	.done .lamp {
		background: var(--c-muted);
	}
	.colname {
		background: none;
		border: 0;
		padding: 0;
		cursor: text;
		text-transform: uppercase;
		letter-spacing: 0.12em;
		font-size: var(--fs-xs);
	}
	.rename {
		padding: 1px 4px;
		font-size: var(--fs-xs);
		width: 120px;
	}
	.cards {
		list-style: none;
		margin: 0;
		padding: 8px;
		display: flex;
		flex-direction: column;
		gap: 6px;
		min-height: 60px;
		flex: 1;
	}
	.card {
		border: var(--rule);
		border-left: 2px solid var(--c-project);
		background: var(--surface-2);
	}
	.done .card {
		border-left-color: var(--c-muted);
	}
	.done .card-title {
		color: var(--fg-dim);
	}
	.card.prio-high {
		border-left-color: var(--pink);
	}
	.card.prio-urgent {
		border-left-color: var(--orange);
	}
	.card.pending {
		opacity: 0.7;
	}
	/* The dnd library places the dragged copy in screen pixels, but the page is zoomed by the
	   display scale. Cancel the zoom on the copy itself and put it back on its contents. */
	:global(#dnd-action-dragged-el) {
		zoom: calc(1 / var(--ui-scale, 1));
	}
	:global(#dnd-action-dragged-el > *) {
		zoom: var(--ui-scale, 1);
	}
	.card-btn {
		display: flex;
		flex-direction: column;
		gap: 4px;
		width: 100%;
		background: none;
		border: 0;
		padding: 7px 9px;
		text-align: left;
		cursor: grab;
	}
	.card-btn:hover .card-title {
		color: var(--orange);
	}
	.card-meta {
		display: flex;
		gap: 8px;
		flex-wrap: wrap;
		font-size: var(--fs-xs);
	}
	.tags {
		display: flex;
		flex-wrap: wrap;
		padding: 0 9px 6px;
	}
	.due {
		color: var(--cyan);
	}
	.progress {
		color: var(--fg-dim);
	}
	.progress.full {
		color: var(--green);
	}
	.checks {
		list-style: none;
		margin: 0;
		padding: 0 9px 6px;
		display: flex;
		flex-direction: column;
		gap: 2px;
		font-size: var(--fs-sm);
	}
	.checks label {
		display: flex;
		align-items: baseline;
		gap: 6px;
		cursor: pointer;
	}
	.checks input {
		width: auto;
		margin: 0;
		accent-color: var(--orange);
	}
	.checks .ticked span {
		color: var(--fg-dim);
		text-decoration: line-through;
	}
	.card-actions {
		display: flex;
		justify-content: flex-end;
		padding: 0 6px 5px;
	}
	.today {
		background: none;
		border: 1px solid transparent;
		padding: 0 5px;
		font-size: var(--fs-xs);
		text-transform: uppercase;
		letter-spacing: 0.08em;
		color: var(--fg-dim);
		cursor: pointer;
	}
	.today:hover {
		border-color: var(--line-strong);
		color: var(--orange);
	}
	.today.on {
		color: var(--orange);
		border-color: var(--orange);
	}
	.cc {
		font-size: 9px;
		border: 1px solid var(--purple);
		color: var(--purple);
		padding: 0 3px;
	}
	.add {
		padding: 0 8px 8px;
	}
	.add input {
		background: transparent;
		border-style: dashed;
		font-size: var(--fs-sm);
	}
	.addcol {
		padding-top: 4px;
	}
	.menu {
		position: relative;
	}
	.menu summary {
		list-style: none;
		cursor: pointer;
		padding: 0 4px;
		color: var(--fg-dim);
	}
	.menu summary::-webkit-details-marker {
		display: none;
	}
	.menu-body {
		position: absolute;
		right: 0;
		top: 18px;
		z-index: 10;
		background: var(--surface);
		border: 1px solid var(--line-strong);
		display: flex;
		flex-direction: column;
		min-width: 170px;
		text-transform: none;
		letter-spacing: 0;
	}
	.menu-body button {
		background: none;
		border: 0;
		border-bottom: var(--rule);
		text-align: left;
		padding: 6px 10px;
		cursor: pointer;
		font-size: var(--fs-sm);
	}
	.menu-body button:hover {
		background: var(--surface-2);
		color: var(--orange);
	}
	.menu-body .danger {
		color: var(--pink);
	}
</style>
