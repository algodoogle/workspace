<script lang="ts">
	/** The projects list: status, priority, next action and open/total subtasks. */
	import { ws } from '#lib/store.svelte.ts';
	import { projectCounts, sortedProjects } from '#lib/views.ts';
	import TagChip from './TagChip.svelte';

	let { showDone = false, compact = false }: { showDone?: boolean; compact?: boolean } = $props();

	const tasks = $derived(Object.values(ws.data.tasks));
	const projects = $derived(
		sortedProjects(Object.values(ws.data.projects)).filter((p) => (showDone ? true : compact ? p.status === 'active' : p.status !== 'done'))
	);
</script>

{#if projects.length}
	<table class="grid" class:compact>
		<thead>
			<tr>
				<th>Project</th>
				{#if !compact}<th>Status</th><th>Pri</th>{/if}
				<th>Next action</th>
				<th class="r">Open</th>
			</tr>
		</thead>
		<tbody>
			{#each projects as p (p.id)}
				{@const c = projectCounts(tasks, p.id)}
				<tr class:muted={p.status !== 'active'} class:pending={p._pending}>
					<td>
						<a href="/projects/{p.id}" class="pname">{p.name}</a>
						{#if !compact}{#each p.tags as tag (tag)} <TagChip {tag} domain="project" />{/each}{/if}
					</td>
					{#if !compact}
						<td class="status {p.status}">{p.status.replace('_', ' ')}</td>
						<td class="prio {p.priority}">{p.priority}</td>
					{/if}
					<td class="next">{p.next_action || '—'}</td>
					<td class="r num">{c.open}<span class="dim">/{c.open + c.done}</span></td>
				</tr>
			{/each}
		</tbody>
	</table>
{:else}
	<p class="empty">No projects yet.</p>
{/if}

<style>
	.grid {
		width: 100%;
		border-collapse: collapse;
	}
	.grid th {
		text-align: left;
		font-size: 10px;
		text-transform: uppercase;
		letter-spacing: 0.12em;
		color: var(--fg-dim);
		font-weight: normal;
		padding: 5px 10px;
		border-bottom: var(--rule);
	}
	.grid td {
		padding: 6px 10px;
		border-bottom: var(--rule);
		vertical-align: top;
	}
	.grid tr:last-child td {
		border-bottom: 0;
	}
	.grid tbody tr:hover {
		background: var(--surface-2);
	}
	.r {
		text-align: right;
	}
	.pname {
		color: var(--c-project);
		font-weight: 700;
	}
	.muted .pname {
		color: var(--c-muted);
	}
	.pending {
		opacity: 0.7;
	}
	.status {
		font-size: var(--fs-xs);
		text-transform: uppercase;
		letter-spacing: 0.08em;
	}
	.status.active {
		color: var(--c-project);
	}
	.status.on_hold,
	.status.done {
		color: var(--c-muted);
	}
	.prio {
		font-size: var(--fs-xs);
		color: var(--fg-dim);
	}
	.prio.high {
		color: var(--pink);
	}
	.prio.urgent {
		color: var(--orange);
	}
	.next {
		color: var(--fg-dim);
	}
	.compact .next {
		font-size: var(--fs-sm);
	}
	:global([data-phone]) .grid:not(.compact) th:nth-child(3),
	:global([data-phone]) .grid:not(.compact) td:nth-child(3),
	:global([data-phone]) .grid:not(.compact) th:nth-child(4),
	:global([data-phone]) .grid:not(.compact) td:nth-child(4) {
		display: none;
	}
</style>
