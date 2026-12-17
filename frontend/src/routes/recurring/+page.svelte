<script lang="ts">
	import KeyButton from '#lib/components/KeyButton.svelte';
	import Modal from '#lib/components/Modal.svelte';
	import TagChip from '#lib/components/TagChip.svelte';
	import { localDate, ws } from '#lib/store.svelte.ts';
	import type { Recurring } from '#lib/types.ts';
	import { recurrenceLabel } from '#lib/views.ts';

	const today = localDate();
	let editing = $state<Partial<Recurring> | null>(null);
	const rules = $derived(Object.values(ws.data.recurring).sort((a, b) => Number(b.active) - Number(a.active) || a.next_due.localeCompare(b.next_due)));

	function save() {
		const r = editing;
		if (!r?.title?.trim() || !r.anchor_date) return;
		const body: Partial<Recurring> = {
			title: r.title.trim(), description_md: r.description_md ?? '', freq: r.freq ?? 'weekly', interval: Number(r.interval) || 1,
			anchor_date: r.anchor_date, tags: r.tags ?? [], priority: r.priority ?? 'normal', domain: 'life', active: r.active ?? true
		};
		if (r.id) {
			if (r.next_due) body.next_due = r.next_due;
			ws.update('recurring', r.id, body, `edit rule "${body.title}"`);
		} else ws.create('recurring', { ...body, next_due: body.anchor_date }, `add rule "${body.title}"`);
		editing = null;
	}
</script>

<div class="wrap">
	<div class="row head">
		<div class="label">Recurring rules: they prompt in Today and never create tasks on their own</div>
		<span class="spacer"></span>
		<KeyButton variant="primary" size="sm" onclick={() => (editing = { freq: 'weekly', interval: 1, anchor_date: today, active: true, tags: [] })}>+ Rule</KeyButton>
	</div>
	<section class="enclosure">
		<header>Rules <span class="count num">{rules.length}</span></header>
		{#if rules.length}
			<table class="grid">
				<thead><tr><th>Title</th><th>Schedule</th><th>Next due</th><th>Last done</th><th></th></tr></thead>
				<tbody>
					{#each rules as r (r.id)}
						<tr class:off={!r.active} class:pending={r._pending}>
							<td>{r.title} {#each r.tags as tag (tag)}<TagChip {tag} />{/each}</td>
							<td class="num">{recurrenceLabel(r)}</td>
							<td class="num" class:due={r.next_due <= today}>{r.next_due}</td>
							<td class="num dim">{r.last_done_at?.slice(0, 10) ?? '—'}</td>
							<td class="r">
								<KeyButton size="sm" variant="ghost" onclick={() => (editing = { ...r })}>Edit</KeyButton>
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		{:else}
			<p class="empty">e.g. Pay rent: monthly on the 1st. Laundry: weekly.</p>
		{/if}
	</section>
</div>

{#if editing}
	<Modal title={editing.id ? 'Edit rule' : 'New recurring rule'} onclose={() => (editing = null)}>
		<div class="form">
			<label class="full"><span class="label">Title</span><input type="text" bind:value={editing.title} placeholder="Pay rent" /></label>
			<label>
				<span class="label">Repeats</span>
				<select bind:value={editing.freq}>
					<option value="daily">Daily</option><option value="weekly">Weekly</option><option value="monthly">Monthly</option><option value="yearly">Yearly</option>
				</select>
			</label>
			<label><span class="label">Every N</span><input type="number" min="1" bind:value={editing.interval} /></label>
			<label><span class="label">Starting / anchor</span><input type="date" bind:value={editing.anchor_date} /></label>
			{#if editing.id}<label><span class="label">Next due</span><input type="date" bind:value={editing.next_due} /></label>{/if}
			<label>
				<span class="label">Priority</span>
				<select bind:value={editing.priority}>
					<option value="low">Low</option><option value="normal">Normal</option><option value="high">High</option><option value="urgent">Urgent</option>
				</select>
			</label>
			<label>
				<span class="label">Tags</span>
				<input type="text" value={(editing.tags ?? []).join(' ')} oninput={(e) => editing && (editing.tags = e.currentTarget.value.split(/\s+/).filter(Boolean))} />
			</label>
			<label class="full check">
				<input type="checkbox" bind:checked={editing.active} /> <span>Active</span>
			</label>
			<p class="full dim small">Monthly rules on the 29th–31st fall on the last day of shorter months.</p>
		</div>
		{#snippet footer()}
			{#if editing?.id}
				<KeyButton variant="danger" onclick={() => { if (editing?.id && confirm('Delete rule?')) { ws.remove('recurring', editing.id, 'delete rule'); editing = null; } }}>Delete</KeyButton>
			{/if}
			<span class="spacer"></span>
			<KeyButton onclick={() => (editing = null)}>Cancel</KeyButton>
			<KeyButton variant="primary" onclick={save}>Save</KeyButton>
		{/snippet}
	</Modal>
{/if}

<style>
	.wrap {
		max-width: 900px;
		margin: 0 auto;
	}
	.head {
		margin-bottom: 10px;
	}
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
		padding: 5px 10px;
		border-bottom: var(--rule);
	}
	.r {
		text-align: right;
	}
	.off {
		color: var(--c-muted);
	}
	.pending {
		opacity: 0.7;
	}
	.due {
		color: var(--orange);
	}
	.form {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
		gap: 10px;
	}
	.form label {
		display: flex;
		flex-direction: column;
		gap: 4px;
	}
	.form .check {
		flex-direction: row;
		align-items: center;
	}
	.full {
		grid-column: 1 / -1;
	}
	.small {
		font-size: var(--fs-xs);
		margin: 0;
	}
</style>
