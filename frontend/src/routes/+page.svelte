<script lang="ts">
	import EmailCard from '#lib/components/EmailCard.svelte';
	import KeyButton from '#lib/components/KeyButton.svelte';
	import NewProject from '#lib/components/NewProject.svelte';
	import ProjectsTable from '#lib/components/ProjectsTable.svelte';
	import TaskEditor from '#lib/components/TaskEditor.svelte';
	import TaskRow from '#lib/components/TaskRow.svelte';
	import { localDate, ws } from '#lib/store.svelte.ts';
	import type { Task } from '#lib/types.ts';
	import { homeToday, parseTags, pendingTriage, recurrenceLabel } from '#lib/views.ts';
	import { onMount } from 'svelte';

	const today = localDate();
	// completed_at is stored in UTC; midnight local, expressed in UTC:
	const startUtc = new Date(`${today}T00:00:00`).toISOString().slice(0, 19);
	let editing = $state<Task | null>(null);
	let quick = $state('');
	let scanning = $state<false | 'new' | 'unread'>(false);
	let inbox = $state<any>(null);

	const view = $derived(
		homeToday(Object.values(ws.data.tasks), Object.values(ws.data.recurring), Object.values(ws.data.jobs), today, startUtc)
	);
	const openCount = $derived(view.tasks.length + view.recurring.length + view.inProgress.length + view.jobTasks.length + view.jobs.length);
	const pending = $derived(pendingTriage(Object.values(ws.data.triage)));
	const emails = $derived(pending.filter((t) => t.source === 'email'));
	const proposals = $derived(pending.length - emails.length);
	const activeProjects = $derived(Object.values(ws.data.projects).filter((p) => p.status === 'active').length);

	onMount(async () => {
		try {
			inbox = await ws.inboxStatus();
		} catch {
			inbox = null;
		}
	});

	function add(e: SubmitEvent) {
		e.preventDefault();
		const { text, tags } = parseTags(quick);
		if (!text) return;
		ws.addTask({ title: text, tags, domain: 'life' });
		quick = '';
	}

	async function refresh(unread = false) {
		scanning = unread ? 'unread' : 'new';
		try {
			const res = await ws.scanInbox(unread);
			const byClaude = res.claude_reviewed ? `, ${res.claude_reviewed} reviewed by Claude` : '';
			const again = res.rechecked ? `, ${res.rechecked} rechecked` : '';
			ws.notify(`Checked ${res.scanned} ${unread ? 'unread ' : ''}email(s), ${res.staged} new${again}${byClaude}`);
			if (res.claude_failed) ws.notify(`Claude couldn't review ${res.claude_failed} email(s): ${res.claude_error}. Used the built-in rules instead.`, 'warn');
			inbox = await ws.inboxStatus();
		} catch (e: any) {
			ws.notify(e?.message ?? 'Check failed', 'err');
		} finally {
			scanning = false;
		}
	}

	let newProject = $state(false);
</script>

<div class="home">
	<!-- 1 · TO DO TODAY -->
	<section class="enclosure col todo">
		<header>
			<span class="tag">01</span> To do today
			<span class="count num">{openCount}</span>
			<span class="spacer"></span>
			<KeyButton size="sm" href="/today">List</KeyButton>
		</header>
		<form class="quick" onsubmit={add}>
			<span class="prompt">&gt;</span>
			<input type="text" bind:value={quick} placeholder="add a to-do #errand" aria-label="Add a to-do" />
		</form>

		{#if view.recurring.length}
			<div class="sub label">Recurring due</div>
			<ul class="list">
				{#each view.recurring as r (r.id)}
					<li class:pending={r._pending}>
						<span class="ring">↻</span>
						<span class="grow">{r.title} <span class="dim">· {recurrenceLabel(r)}</span></span>
						<KeyButton size="sm" variant="primary" title="Mark done now" onclick={() => ws.recurringAction(r.id, 'done')}>Done</KeyButton>
						<KeyButton size="sm" variant="ghost" title="Skip this occurrence" onclick={() => ws.recurringAction(r.id, 'skip')}>Skip</KeyButton>
					</li>
				{/each}
			</ul>
		{/if}

		<div class="sub label">Due &amp; to-do</div>
		{#if view.tasks.length}
			<ul class="list">
				{#each view.tasks as t (t.id)}<TaskRow task={t} onopen={(x) => (editing = x)} showProject />{/each}
			</ul>
		{:else}
			<p class="empty">Clear. Nothing due.</p>
		{/if}

		{#if view.inProgress.length}
			<div class="sub label">In progress on boards</div>
			<ul class="list">
				{#each view.inProgress as t (t.id)}<TaskRow task={t} onopen={(x) => (editing = x)} showProject />{/each}
			</ul>
		{/if}

		{#if view.jobs.length || view.jobTasks.length}
			<div class="sub label">Job search</div>
			<ul class="list">
				{#each view.jobs as j (j.id)}
					<li>
						<span class="jdot"></span>
						<a href="/jobs" class="grow">{j.company} <span class="dim">· {j.next_action || j.stage}</span></a>
						<span class="num dim small">{j.next_action_at?.slice(11, 16)}</span>
					</li>
				{/each}
				{#each view.jobTasks as t (t.id)}<TaskRow task={t} onopen={(x) => (editing = x)} />{/each}
			</ul>
		{/if}
		{#if view.done.length}
			<p class="foot num">{view.done.length} done today</p>
		{/if}
	</section>

	<!-- 2 · EMAIL -->
	<section class="enclosure col mail">
		<header>
			<span class="lamp" class:on={!!scanning}></span>
			<span class="tag">02</span> Email
			<span class="count num">{emails.length}</span>
			<span class="spacer"></span>
			<KeyButton size="sm" onclick={() => refresh(true)} disabled={!!scanning || !inbox?.configured} title="Recheck every unread email in the inbox, not just new ones (read-only)">
				{scanning === 'unread' ? 'Rechecking…' : 'Recheck unread'}
			</KeyButton>
			<KeyButton size="sm" variant="primary" onclick={() => refresh()} disabled={!!scanning || !inbox?.configured} title="Check for new email since the last check (read-only)">
				{scanning === 'new' ? 'Checking…' : '↻ Check new'}
			</KeyButton>
		</header>
		<p class="status">
			{#if inbox?.configured}
				Last checked <span class="num">{inbox.last_scan_at?.slice(0, 16).replace('T', ' ') ?? 'never'}</span>
				· {inbox.claude_review ? 'Claude reviews unread mail' : 'Rules only (no Claude API key)'}
			{:else if inbox}
				Email isn't connected. <a href="/settings" class="setup">Connect Gmail in Settings</a>.
			{:else}
				Inbox status unavailable offline.
			{/if}
		</p>
		{#if emails.length}
			<ul class="list mails">
				{#each emails as item (item.id)}<EmailCard {item} />{/each}
			</ul>
		{:else}
			<p class="empty">No emails waiting. Press Check new, or Recheck unread to look through every unread email.</p>
		{/if}
		{#if proposals}
			<a class="foot link" href="/triage">{proposals} suggestion{proposals === 1 ? '' : 's'} from Claude in the Email tab →</a>
		{/if}
	</section>

	<!-- 3 · ACTIVE PROJECTS -->
	<section class="enclosure col projects">
		<header>
			<span class="tag">03</span> Active projects
			<span class="count num">{activeProjects}</span>
			<span class="spacer"></span>
			<KeyButton size="sm" onclick={() => (newProject = true)}>+ Project</KeyButton>
		</header>
		<ProjectsTable compact />
	</section>
</div>

{#if editing}<TaskEditor task={editing} onclose={() => (editing = null)} />{/if}

{#if newProject}<NewProject onclose={() => (newProject = false)} />{/if}

<style>
	.home {
		display: grid;
		grid-template-columns: repeat(3, minmax(0, 1fr));
		gap: 14px;
		align-items: start;
	}
	.tag {
		font-family: var(--font-mono);
		padding: 0 4px;
		color: var(--bg);
	}
	.todo .tag {
		background: var(--c-life);
	}
	.mail .tag {
		background: var(--cyan);
	}
	.projects .tag {
		background: var(--c-project);
	}
	.sub {
		padding: 6px 10px 4px;
		border-top: var(--rule);
		border-bottom: var(--rule);
		background: var(--surface-2);
	}
	.quick {
		display: flex;
		align-items: center;
		gap: 6px;
		padding: 8px 10px;
	}
	.quick input {
		flex: 1;
	}
	.prompt {
		color: var(--orange);
		font-family: var(--font-mono);
	}
	.ring {
		color: var(--orange);
	}
	.grow {
		flex: 1;
	}
	.jdot {
		width: 6px;
		height: 6px;
		background: var(--c-job);
	}
	.small {
		font-size: var(--fs-xs);
	}
	.pending {
		opacity: 0.7;
	}
	.foot {
		margin: 0;
		padding: 6px 10px;
		border-top: var(--rule);
		font-size: var(--fs-xs);
		color: var(--fg-dim);
	}
	.link {
		display: block;
	}
	.setup {
		color: var(--orange);
	}
	.link:hover {
		color: var(--orange);
	}
	.status {
		margin: 0;
		padding: 6px 10px;
		font-size: var(--fs-xs);
		color: var(--fg-dim);
		border-bottom: var(--rule);
	}
	/* Two scan buttons: wrap onto a second line rather than clip on narrow columns. */
	.mail header {
		flex-wrap: wrap;
		row-gap: 4px;
	}
	.mails :global(li + li) {
		border-top: var(--rule);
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
	:global([data-narrow]) .home {
		grid-template-columns: 1fr;
	}
</style>
