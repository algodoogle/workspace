<script lang="ts">
	import KeyButton from '#lib/components/KeyButton.svelte';
	import { ws } from '#lib/store.svelte.ts';
	import type { Triage, TriageType } from '#lib/types.ts';
	import { pendingTriage } from '#lib/views.ts';
	import { TRIAGE_TYPES as TYPES, approvalPayload, retypePayload, titleKey } from '#lib/triage.ts';
	import { onMount } from 'svelte';

	let scanning = $state<false | 'new' | 'unread'>(false);
	let status = $state<any>(null);
	let edits = $state<Record<number, { type: TriageType; payload: Record<string, any> }>>({});
	let showResolved = $state(false);

	const items = $derived(pendingTriage(Object.values(ws.data.triage)));
	const resolved = $derived(
		Object.values(ws.data.triage).filter((t) => t.status !== 'pending').sort((a, b) => b.id - a.id).slice(0, 40)
	);
	const projects = $derived(Object.values(ws.data.projects).filter((p) => p.status !== 'done'));

	onMount(async () => {
		try {
			status = await ws.inboxStatus();
		} catch {
			status = null;
		}
	});

	function edit(item: Triage) {
		return (edits[item.id] ??= { type: item.proposed_type, payload: structuredClone($state.snapshot(item.payload)) as Record<string, any> });
	}

	function retype(item: Triage, type: TriageType) {
		const e = edit(item);
		e.payload = retypePayload(e.payload, type, projects[0]?.id ?? null);
		e.type = type;
	}

	function approve(item: Triage) {
		const e = edit(item);
		const payload = approvalPayload(e.type, e.payload);
		if (typeof payload === 'string') return ws.notify(payload, 'warn');
		ws.approveTriage(item.id, e.type, payload);
		delete edits[item.id];
		ws.notify('Approved');
	}

	async function scan(unread = false) {
		scanning = unread ? 'unread' : 'new';
		try {
			const res = await ws.scanInbox(unread);
			const again = res.rechecked ? `, ${res.rechecked} rechecked` : '';
			ws.notify(`Scanned ${res.scanned} ${unread ? 'unread ' : ''}message(s), ${res.staged} new suggestion(s)${again}`);
			status = await ws.inboxStatus();
		} catch (e: any) {
			ws.notify(e?.message ?? 'Scan failed', 'err');
		} finally {
			scanning = false;
		}
	}

</script>

<div class="triage">
	<section class="enclosure inbox">
		<header>
			<span class="lamp" class:on={!!scanning}></span>
			Read-only inbox
			<span class="spacer"></span>
			<KeyButton onclick={() => scan(true)} disabled={!!scanning || !status?.configured} title="Recheck every unread email, not just new ones">
				{scanning === 'unread' ? 'Rechecking…' : 'Recheck unread'}
			</KeyButton>
			<KeyButton variant="primary" onclick={() => scan()} disabled={!!scanning || !status?.configured} title="Check for new email since the last scan">
				{scanning === 'new' ? 'Scanning…' : 'Check new'}
			</KeyButton>
		</header>
		<div class="pad row wrap">
			{#if status?.configured}
				<span class="label">Mailbox</span><span>{status.mailbox}</span>
				<span class="label">Last scan</span><span class="num">{status.last_scan_at ?? 'never'}</span>
				{#if status.last_scan_at}<span class="dim">({status.last_seen} read, {status.last_staged} staged)</span>{/if}
			{:else if status}
				<span class="dim">Email isn't connected. <a href="/settings">Connect Gmail in Settings</a>.</span>
			{:else}
				<span class="dim">Inbox status unavailable offline.</span>
			{/if}
		</div>
		<p class="note">Read-only: nothing is sent, deleted or marked as read. Scans only run when you press the button.</p>
	</section>

	<div class="label">Waiting for you · {items.length}</div>

	{#each items as item (item.id)}
		{@const e = edits[item.id]}
		{@const type = e?.type ?? item.proposed_type}
		{@const payload = (e?.payload ?? item.payload) as Record<string, any>}
		<article class="enclosure item {item.source}">
			<header>
				<span class="src">{item.source === 'email' ? 'MAIL' : 'CLAUDE'}</span>
				<span>{item.reason}</span>
				{#if item.received_at}<span class="dim num">{item.received_at.slice(0, 16).replace('T', ' ')}</span>{/if}
				<span class="spacer"></span>
				<select class="type" value={type} onchange={(ev) => retype(item, ev.currentTarget.value as TriageType)}>
					{#each TYPES as t (t.key)}<option value={t.key}>{t.label}</option>{/each}
				</select>
			</header>
			<div class="fields">
				<label class="full">
					<span class="label">{titleKey(type).replace('_md', '')}</span>
					<input type="text" value={payload[titleKey(type)] ?? ''} oninput={(ev) => (edit(item).payload[titleKey(type)] = ev.currentTarget.value)} />
				</label>
				{#if type === 'project_task'}
					<label>
						<span class="label">Project</span>
						<select value={payload.project_id ?? null} onchange={(ev) => (edit(item).payload.project_id = Number(ev.currentTarget.value) || null)}>
							<option value={null}>Choose…</option>
							{#each projects as p (p.id)}<option value={p.id}>{p.name}</option>{/each}
						</select>
					</label>
				{/if}
				{#if type.endsWith('_task')}
					<label>
						<span class="label">Due</span>
						<input type="datetime-local" value={(payload.due_at ?? '').slice(0, 16)} oninput={(ev) => (edit(item).payload.due_at = ev.currentTarget.value ? `${ev.currentTarget.value}:00` : null)} />
					</label>
					<label>
						<span class="label">Priority</span>
						<select value={payload.priority ?? 'normal'} onchange={(ev) => (edit(item).payload.priority = ev.currentTarget.value)}>
							<option value="low">Low</option><option value="normal">Normal</option><option value="high">High</option><option value="urgent">Urgent</option>
						</select>
					</label>
				{/if}
				{#if type === 'job'}
					<label>
						<span class="label">Role</span>
						<input type="text" value={payload.role ?? ''} oninput={(ev) => (edit(item).payload.role = ev.currentTarget.value)} />
					</label>
					<label>
						<span class="label">Stage</span>
						<select value={payload.stage ?? 'new'} onchange={(ev) => (edit(item).payload.stage = ev.currentTarget.value)}>
							<option value="new">New</option><option value="applied">Applied</option><option value="interview">Interview</option><option value="followup">Follow-up</option><option value="closed">Closed</option>
						</select>
					</label>
				{/if}
			</div>
			{#if item.snippet}
				<details class="snippet">
					<summary class="label">Source</summary>
					<pre>{item.snippet}</pre>
				</details>
			{/if}
			<footer class="row">
				<span class="spacer"></span>
				<KeyButton variant="ghost" onclick={() => ws.discardTriage(item.id)}>Discard</KeyButton>
				<KeyButton variant="primary" onclick={() => approve(item)}>Approve</KeyButton>
			</footer>
		</article>
	{:else}
		<p class="empty enclosure">Queue empty. Suggestions from Claude Code and inbox scans land here.</p>
	{/each}

	{#if resolved.length}
		<KeyButton size="sm" led active={showResolved} onclick={() => (showResolved = !showResolved)}>History</KeyButton>
		{#if showResolved}
			<ul class="list enclosure">
				{#each resolved as t (t.id)}
					<li>
						<span class={t.status === 'approved' ? 'ok' : 'dim'}>{t.status === 'approved' ? '✓' : '×'}</span>
						<span class="dim">{String(t.payload.title ?? t.payload.company ?? t.payload.name ?? t.reason)}</span>
						<span class="label">{t.source} · {t.status}</span>
					</li>
				{/each}
			</ul>
		{/if}
	{/if}
</div>

<style>
	.triage {
		max-width: 900px;
		margin: 0 auto;
		display: flex;
		flex-direction: column;
		gap: 12px;
	}
	.pad {
		padding: 10px 12px 4px;
		gap: 10px;
	}
	.wrap {
		flex-wrap: wrap;
	}
	.note {
		margin: 0;
		padding: 0 12px 10px;
		font-size: var(--fs-xs);
		color: var(--fg-dim);
	}
	.lamp {
		width: 7px;
		height: 7px;
		background: var(--line-strong);
	}
	.lamp.on {
		background: var(--orange);
		box-shadow: 0 0 6px var(--orange);
	}
	.item {
		border-left: 2px solid var(--purple);
	}
	.item.email {
		border-left-color: var(--cyan);
	}
	.src {
		font-size: 9px;
		border: 1px solid currentColor;
		padding: 0 4px;
		color: var(--purple);
	}
	.email .src {
		color: var(--cyan);
	}
	.type {
		width: auto;
		padding: 2px 6px;
		font-size: var(--fs-xs);
		text-transform: none;
		letter-spacing: 0;
	}
	.fields {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
		gap: 8px 10px;
		padding: 10px 12px;
	}
	.fields label {
		display: flex;
		flex-direction: column;
		gap: 3px;
	}
	.full {
		grid-column: 1 / -1;
	}
	.snippet {
		padding: 0 12px 8px;
	}
	.snippet pre {
		white-space: pre-wrap;
		font-size: var(--fs-xs);
		color: var(--fg-dim);
		max-height: 220px;
		overflow: auto;
		border: var(--rule);
		padding: 8px;
		margin: 4px 0 0;
	}
	footer {
		padding: 8px 12px;
		border-top: var(--rule);
		background: var(--surface-2);
	}
	.ok {
		color: var(--green);
	}
</style>
