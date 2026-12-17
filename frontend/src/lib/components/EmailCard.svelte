<script lang="ts">
	/** One email suggestion, compact: pick where it goes (to-do, board, jobs…) and add it, or discard. */
	import { ws } from '#lib/store.svelte.ts';
	import { TRIAGE_TYPES, approvalPayload, retypePayload, titleKey } from '#lib/triage.ts';
	import type { Triage, TriageType } from '#lib/types.ts';
	import { untrack } from 'svelte';
	import KeyButton from './KeyButton.svelte';

	let { item }: { item: Triage } = $props();

	const projects = $derived(Object.values(ws.data.projects).filter((p) => p.status !== 'done'));
	// A local, editable copy of the suggestion (the store copy stays untouched until Add).
	let type = $state<TriageType>(untrack(() => item.proposed_type));
	let payload = $state<Record<string, any>>(untrack(() => structuredClone($state.snapshot(item.payload)) as Record<string, any>));
	let open = $state(false);

	function retype(t: TriageType) {
		payload = retypePayload(payload, t, projects[0]?.id ?? null);
		type = t;
	}

	function add() {
		const p = approvalPayload(type, payload);
		if (typeof p === 'string') return ws.notify(p, 'warn');
		ws.approveTriage(item.id, type, p);
		ws.notify(`Added as ${TRIAGE_TYPES.find((t) => t.key === type)?.label.toLowerCase()}`);
	}
</script>

<li class="mail" class:pending={item._pending}>
	<div class="head">
		<button class="reason" onclick={() => (open = !open)} title="Show the email text">
			<span class="caret">{open ? '▾' : '▸'}</span>{item.reason}
		</button>
		{#if item.received_at}<span class="num dim when">{item.received_at.slice(5, 16).replace('T', ' ')}</span>{/if}
	</div>
	<input
		class="title"
		type="text"
		aria-label="Title"
		value={payload[titleKey(type)] ?? ''}
		oninput={(e) => (payload[titleKey(type)] = e.currentTarget.value)}
	/>
	{#if open && item.snippet}<pre class="snippet">{item.snippet}</pre>{/if}
	<div class="controls">
		<select aria-label="Add as" value={type} onchange={(e) => retype(e.currentTarget.value as TriageType)}>
			{#each TRIAGE_TYPES as t (t.key)}<option value={t.key}>{t.label}</option>{/each}
		</select>
		{#if type === 'project_task'}
			<select aria-label="Project" value={payload.project_id ?? null} onchange={(e) => (payload.project_id = Number(e.currentTarget.value) || null)}>
				<option value={null}>Project…</option>
				{#each projects as p (p.id)}<option value={p.id}>{p.name}</option>{/each}
			</select>
		{/if}
		<span class="spacer"></span>
		<KeyButton size="sm" variant="ghost" onclick={() => ws.discardTriage(item.id)}>Discard</KeyButton>
		<KeyButton size="sm" variant="primary" onclick={add}>Add</KeyButton>
	</div>
</li>

<style>
	.mail {
		display: flex;
		flex-direction: column;
		align-items: stretch;
		gap: 6px;
		padding: 8px 10px;
		border-left: 2px solid var(--cyan);
	}
	.pending {
		opacity: 0.6;
	}
	.head {
		display: flex;
		align-items: baseline;
		gap: 8px;
	}
	.reason {
		flex: 1;
		text-align: left;
		background: none;
		border: 0;
		padding: 0;
		color: var(--cyan);
		font-size: var(--fs-xs);
		text-transform: uppercase;
		letter-spacing: 0.08em;
		cursor: pointer;
	}
	.caret {
		display: inline-block;
		width: 1.1em;
	}
	.when {
		font-size: var(--fs-xs);
	}
	.title {
		width: 100%;
	}
	.snippet {
		white-space: pre-wrap;
		font-size: var(--fs-xs);
		color: var(--fg-dim);
		max-height: 180px;
		overflow: auto;
		border: var(--rule);
		padding: 6px;
		margin: 0;
	}
	.controls {
		display: flex;
		align-items: center;
		gap: 6px;
		flex-wrap: wrap;
	}
	.controls select {
		width: auto;
		padding: 2px 6px;
		font-size: var(--fs-xs);
	}
</style>
