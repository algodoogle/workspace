<script lang="ts">
	import type { TaskStatus } from '#lib/types.ts';

	interface Props {
		status: TaskStatus;
		/** colour of an open item: the domain colour */
		tone?: 'life' | 'project' | 'job' | 'idea';
		onclick?: () => void;
		title?: string;
	}
	let { status, tone = 'life', onclick, title }: Props = $props();
	const label = $derived(title ?? (status === 'done' ? 'Mark not done' : 'Mark done'));
</script>

<button class="pip {status} {tone}" {onclick} title={label} aria-label={label} disabled={!onclick}>
	{#if status === 'done'}
		<svg viewBox="0 0 10 10" aria-hidden="true"><path d="M2 5.2 4.1 7.3 8 2.8" /></svg>
	{:else if status === 'in_progress'}
		<span class="half"></span>
	{:else if status === 'on_hold'}
		<span class="bar"></span>
	{/if}
</button>

<style>
	.pip {
		width: 14px;
		height: 14px;
		padding: 0;
		border: 1px solid currentColor;
		background: transparent;
		display: inline-grid;
		place-items: center;
		cursor: pointer;
		flex: none;
	}
	.pip:disabled {
		cursor: default;
	}
	.life {
		color: var(--c-life);
	}
	.project {
		color: var(--c-project);
	}
	.job {
		color: var(--c-job);
	}
	.idea {
		color: var(--c-idea);
	}
	.pip:hover:not(:disabled) {
		background: color-mix(in srgb, currentColor 18%, transparent);
	}
	.done {
		color: var(--c-muted);
		background: var(--c-muted);
	}
	.on_hold {
		color: var(--c-muted);
	}
	svg {
		width: 10px;
		height: 10px;
		fill: none;
		stroke: var(--bg);
		stroke-width: 1.6;
	}
	.half {
		width: 6px;
		height: 12px;
		background: currentColor;
		justify-self: start;
	}
	.bar {
		width: 6px;
		height: 2px;
		background: currentColor;
	}
</style>
