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
</script>

<li class:done={task.status === 'done'} class:pending={task._pending}>
	<StatusPip
		status={task.status}
		{tone}
		onclick={() => ws.setTaskStatus(task, task.status === 'done' ? 'todo' : 'done')}
	/>
	<button class="title" onclick={() => onopen(task)}>
		{#if task.priority === 'urgent' || task.priority === 'high'}<span class="prio {task.priority}">{task.priority === 'urgent' ? '!!' : '!'}</span>{/if}
		<span class="text">{task.title}</span>
		{#if task.recurrence_id}<span class="dim" title="From a recurring rule">↻</span>{/if}
		{#if task.origin === 'claude'}<span class="origin" title="Added by Claude Code">CC</span>{/if}
		{#if task.origin === 'inbox'}<span class="origin" title="From inbox scan">IN</span>{/if}
		{#if showProject && project}<span class="proj">{project.name}</span>{/if}
		{#each task.tags as tag (tag)}<TagChip {tag} />{/each}
	</button>
	<span class="meta num" class:overdue={task.overdue}>{formatDue(task.due_at, today)}</span>
</li>

<style>
	/* Inline flow, so a long title wraps like text and the flag/tags follow it. */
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
	.proj {
		font-size: var(--fs-xs);
		color: var(--c-project);
	}
</style>
