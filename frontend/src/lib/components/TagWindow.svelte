<script lang="ts">
	import { untrack } from 'svelte';
	import { localDate, ws } from '#lib/store.svelte.ts';
	import type { Task } from '#lib/types.ts';
	import { PRIO, TAG_PALETTE, tagKey } from '#lib/views.ts';
	import KeyButton from './KeyButton.svelte';
	import Modal from './Modal.svelte';
	import TaskEditor from './TaskEditor.svelte';
	import TaskRow from './TaskRow.svelte';

	/** Everything with one tag, plus renaming, colouring and deleting the tag itself. */
	let { tag, onclose }: { tag: string; onclose: () => void } = $props();

	const today = localDate();
	let name = $state(untrack(() => tag));
	let editing = $state<Task | null>(null);
	let busy = $state(false);
	let error = $state('');

	const has = (r: { tags?: string[] }) => (r.tags ?? []).some((t) => tagKey(t) === tag);
	const tasks = $derived(
		Object.values(ws.data.tasks)
			.filter(has)
			.sort((a, b) => (a.due_at ?? '9999').localeCompare(b.due_at ?? '9999') || PRIO[a.priority] - PRIO[b.priority] || a.id - b.id)
			.map((t) => ({ ...t, overdue: t.status !== 'done' && !!t.due_at && t.due_at < today }))
	);
	const open = $derived(tasks.filter((t) => t.status !== 'done'));
	const done = $derived(tasks.filter((t) => t.status === 'done'));
	const others = $derived.by(() => {
		const count = (rows: { tags?: string[] }[], one: string, many: string) => {
			const n = rows.filter(has).length;
			return n ? [`${n} ${n === 1 ? one : many}`] : [];
		};
		return [
			...count(Object.values(ws.data.projects), 'project', 'projects'),
			...count(Object.values(ws.data.ideas), 'idea', 'ideas'),
			...count(Object.values(ws.data.jobs), 'job', 'jobs'),
			...count(Object.values(ws.data.recurring), 'recurring rule', 'recurring rules')
		];
	});
	const color = $derived(ws.tagColors[tag] ?? '');
	const newName = $derived(tagKey(name));

	async function run(fn: () => Promise<unknown>): Promise<boolean> {
		busy = true;
		error = '';
		try {
			await fn();
			return true;
		} catch (e: any) {
			error = e?.message ?? 'That failed';
			return false;
		} finally {
			busy = false;
		}
	}

	async function rename(e: SubmitEvent) {
		e.preventDefault();
		const to = newName;
		if (!to || to === tag) return;
		const groups = [ws.data.tasks, ws.data.projects, ws.data.ideas, ws.data.jobs, ws.data.recurring];
		const exists = groups.some((g) => Object.values(g).some((r) => (r.tags ?? []).some((t: string) => tagKey(t) === to)));
		if (exists && !confirm(`#${to} is already in use. Merge #${tag} into it? They can't be separated again.`)) return;
		if (await run(() => ws.renameTag(tag, to))) {
			ws.notify(`Renamed #${tag} to #${to}`);
			ws.openTag = to;
		}
	}

	async function del() {
		if (!confirm(`Delete the tag #${tag}? It comes off everything that has it. No tasks are deleted.`)) return;
		if (await run(() => ws.deleteTag(tag))) {
			ws.notify(`Deleted the tag #${tag}`);
			onclose();
		}
	}
</script>

{#if editing}
	<TaskEditor task={editing} onclose={() => (editing = null)} />
{:else}
	<Modal title="Tag #{tag}" {onclose} wide>
		<div class="config">
			<form onsubmit={rename}>
				<label class="label" for="tag-name">Name</label>
				<div class="row">
					<input id="tag-name" type="text" bind:value={name} maxlength="40" autocomplete="off" />
					<KeyButton type="submit" disabled={busy || !newName || newName === tag}>Rename</KeyButton>
				</div>
			</form>
			<div>
				<span class="label">Colour</span>
				<div class="row colors">
					<KeyButton size="sm" led active={!color} disabled={busy} onclick={() => run(() => ws.setTagColor(tag, ''))}>Auto</KeyButton>
					{#each Object.entries(TAG_PALETTE) as [key, css] (key)}
						<button
							type="button"
							class="swatch"
							class:on={color === key}
							style:background={css}
							title={key}
							aria-label={key}
							aria-pressed={color === key}
							disabled={busy}
							onclick={() => run(() => ws.setTagColor(tag, key))}
						></button>
					{/each}
					<label class="custom" class:on={color.startsWith('#')} title="Custom colour">
						<input
							type="color"
							aria-label="Custom colour"
							value={color.startsWith('#') ? color : '#66d9ef'}
							disabled={busy}
							onchange={(e) => {
								const picked = e.currentTarget.value;
								run(() => ws.setTagColor(tag, picked));
							}}
						/>
						Custom
					</label>
				</div>
			</div>
			{#if error}<p class="err" role="alert">{error}</p>{/if}
		</div>

		<section class="enclosure">
			<header>Tasks <span class="count num">{open.length}</span></header>
			{#if open.length}
				<ul class="list">
					{#each open as t (t.id)}<TaskRow task={t} onopen={(x) => (editing = x)} showProject />{/each}
				</ul>
			{:else}
				<p class="empty">No open tasks with this tag.</p>
			{/if}
			{#if done.length}
				<details>
					<summary class="label">Done · {done.length}</summary>
					<ul class="list">
						{#each done as t (t.id)}<TaskRow task={t} onopen={(x) => (editing = x)} showProject />{/each}
					</ul>
				</details>
			{/if}
		</section>
		{#if others.length}<p class="dim also">Also on {others.join(', ')}. Renaming or deleting the tag changes those too.</p>{/if}

		{#snippet footer()}
			<KeyButton variant="danger" disabled={busy} onclick={del}>Delete tag</KeyButton>
			<span class="spacer"></span>
			<KeyButton onclick={onclose}>Close</KeyButton>
		{/snippet}
	</Modal>
{/if}

<style>
	.config {
		display: flex;
		flex-wrap: wrap;
		gap: 12px 24px;
		margin-bottom: 14px;
	}
	.config form {
		flex: 1 1 240px;
	}
	.config .row {
		margin-top: 4px;
	}
	.colors {
		flex-wrap: wrap;
		min-height: 32px;
	}
	.swatch {
		width: 20px;
		height: 20px;
		border: 1px solid var(--line-strong);
		padding: 0;
		cursor: pointer;
	}
	.swatch.on,
	.custom.on input {
		outline: 2px solid var(--fg);
		outline-offset: 2px;
	}
	.custom {
		display: flex;
		align-items: center;
		gap: 6px;
		font-size: var(--fs-xs);
		color: var(--fg-dim);
		cursor: pointer;
	}
	.custom input {
		width: 24px;
		height: 20px;
		padding: 0;
		border: 1px solid var(--line-strong);
		background: none;
		cursor: pointer;
	}
	.err {
		flex-basis: 100%;
		margin: 0;
		color: var(--pink);
		font-size: var(--fs-sm);
	}
	summary {
		padding: 6px 10px;
		border-top: var(--rule);
		cursor: pointer;
	}
	.also {
		margin: 10px 0 0;
		font-size: var(--fs-xs);
	}
</style>
