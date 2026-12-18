<script lang="ts">
	import { localDate, ws } from '#lib/store.svelte.ts';
	import type { Task } from '#lib/types.ts';
	import { formatDue } from '#lib/views.ts';
	import StatusPip from './StatusPip.svelte';
	import TagChip from './TagChip.svelte';

	interface Props {
		task: Task & { overdue?: boolean };
		onopen: (t: Task) => void;
		showProject?: boolean;
	}
	let { task, onopen, showProject = false }: Props = $props();
	const today = localDate();
	const tone = $derived(task.domain === 'job' ? 'job' : task.domain === 'project' ? 'project' : 'life');
	const project = $derived(task.project_id ? ws.data.projects[task.project_id] : null);
	const checks = $derived(task.checklist ?? []);
	const ticked = $derived(checks.filter((c) => c.done).length);

	function tick(i: number) {
		const current = ws.data.tasks[task.id] ?? task;
		ws.setChecklist(current, (current.checklist ?? []).map((c, j) => (j === i ? { ...c, done: !c.done } : { ...c })));
	}
</script>

<li class:done={task.status === 'done'} class:pending={task._pending}>
	<StatusPip
		status={task.status}
		{tone}
		onclick={() => ws.setTaskStatus(task, task.status === 'done' ? 'todo' : 'done')}
	/>
	<div class="main">
		<button class="title" onclick={() => onopen(task)}>
			{#if task.priority === 'urgent' || task.priority === 'high'}<span class="prio {task.priority}">{task.priority === 'urgent' ? '!!' : '!'}</span>{/if}
			<span class="text">{task.title}</span>
			{#if task.recurrence_id}<span class="dim" title="From a recurring rule">↻</span>{/if}
			{#if task.origin === 'claude'}<span class="origin" title="Added by Claude Code">CC</span>{/if}
			{#if task.origin === 'inbox'}<span class="origin" title="From inbox scan">IN</span>{/if}
			{#if showProject && project}<span class="proj">{project.name}</span>{/if}
			{#if checks.length}<span class="num progress" class:full={ticked === checks.length} title="Subtasks done">☑ {ticked}/{checks.length}</span>{/if}
		</button>
		{#each task.tags as tag (tag)}<TagChip {tag} />{/each}
	</div>
	<span class="meta num" class:overdue={task.overdue}>{formatDue(task.due_at, today)}</span>
	{#if checks.length && task.status !== 'done'}
		<ul class="checks">
			{#each checks as c, i (i)}
				<li>
					<label class:ticked={c.done}>
						<input type="checkbox" checked={c.done} onchange={() => tick(i)} />
						<span>{c.text}</span>
					</label>
				</li>
			{/each}
		</ul>
	{/if}
</li>

<style>
	/* The tags are buttons of their own, so they sit beside the title button, not in it. */
	.main {
		display: flex;
		flex-wrap: wrap;
		align-items: baseline;
		column-gap: 6px;
		min-width: 0;
	}
	.main > :global(.chip) {
		margin-left: 0;
	}
	/* Inline flow, so a long title wraps like text and the flags follow it. */
	.title {
		display: block;
		min-width: 0;
		background: none;
		border: 0;
		padding: 0;
		text-align: left;
		cursor: pointer;
	}
	.title > :global(*) {
		margin-right: 6px;
	}
	.text {
		overflow-wrap: anywhere;
	}
	.title:hover .text {
		color: var(--orange);
	}
	.done .text {
		color: var(--c-muted);
		text-decoration: line-through;
	}
	.pending {
		opacity: 0.75;
	}
	.meta {
		font-size: var(--fs-xs);
		color: var(--fg-dim);
		white-space: nowrap;
	}
	.overdue {
		color: var(--orange);
	}
	.prio {
		color: var(--pink);
		font-weight: 700;
	}
	.prio.urgent {
		color: var(--orange);
	}
	.origin {
		font-size: 9px;
		border: 1px solid var(--purple);
		color: var(--purple);
		padding: 0 3px;
		line-height: 14px;
	}
	.progress {
		font-size: var(--fs-xs);
		color: var(--fg-dim);
	}
	.progress.full {
		color: var(--green);
	}
	/* Subtasks sit under the title, in the title's column and the one after it. */
	.checks {
		grid-column: 2 / -1;
		list-style: none;
		margin: 0;
		padding: 0 0 2px;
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
	.proj {
		font-size: var(--fs-xs);
		color: var(--c-project);
	}
</style>
