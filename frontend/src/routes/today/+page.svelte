<script lang="ts">
	import KeyButton from '#lib/components/KeyButton.svelte';
	import TagChip from '#lib/components/TagChip.svelte';
	import TaskEditor from '#lib/components/TaskEditor.svelte';
	import TaskRow from '#lib/components/TaskRow.svelte';
	import { localDate, ws } from '#lib/store.svelte.ts';
	import type { Task } from '#lib/types.ts';
	import { groupByTag, groupByTime, parseTags, recurrenceLabel, todayView, todoList } from '#lib/views.ts';

	const today = localDate();
	// completed_at is stored in UTC; midnight local, expressed in UTC:
	const startUtc = new Date(`${today}T00:00:00`).toISOString().slice(0, 19);
	let editing = $state<Task | null>(null);
	let quick = $state('');

	const view = $derived(
		todayView(Object.values(ws.data.tasks), Object.values(ws.data.recurring), Object.values(ws.data.jobs), today, startUtc)
	);
	// The whole list, not just today's queue, grouped the way the user last chose.
	const GROUP_KEY = 'ws-todo-group';
	let groupBy = $state<'time' | 'tag'>(localStorage.getItem(GROUP_KEY) === 'tag' ? 'tag' : 'time');
	const list = $derived(todoList(Object.values(ws.data.tasks), today));
	const groups = $derived(groupBy === 'tag' ? groupByTag(list) : groupByTime(list, today));

	function setGroup(by: 'time' | 'tag') {
		groupBy = by;
		localStorage.setItem(GROUP_KEY, by);
	}
	const dateLabel = new Date().toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' });

	function add(e: SubmitEvent) {
		e.preventDefault();
		const { text, tags } = parseTags(quick);
		if (!text) return;
		ws.addTask({ title: text, tags, domain: 'life' });
		quick = '';
	}
</script>

<div class="today">
	<div class="head">
		<div>
			<div class="label">Today queue</div>
			<h1>{dateLabel}</h1>
		</div>
		<div class="counter num"><span>{view.tasks.length + view.recurring.length}</span><span class="label">open</span></div>
		<div class="counter num done"><span>{view.done.length}</span><span class="label">done</span></div>
	</div>
	<div class="links">
		<KeyButton size="sm" href="/recurring">↻ Recurring</KeyButton>
		<KeyButton size="sm" href="/jobs">Job pipeline</KeyButton>
		<span class="spacer"></span>
		<span class="label">Group by</span>
		<KeyButton size="sm" led active={groupBy === 'time'} onclick={() => setGroup('time')}>Time</KeyButton>
		<KeyButton size="sm" led active={groupBy === 'tag'} onclick={() => setGroup('tag')}>Tag</KeyButton>
	</div>

	<form class="quick" onsubmit={add}>
		<span class="prompt">&gt;</span>
		<input type="text" bind:value={quick} placeholder="add a chore or errand, e.g. go to shops #errand" />
		<KeyButton type="submit" variant="primary" size="sm">Add</KeyButton>
	</form>

	{#if view.recurring.length}
		<section class="enclosure">
			<header>Recurring due <span class="count num">{view.recurring.length}</span></header>
			<ul class="list">
				{#each view.recurring as r (r.id)}
					<li class="rec" class:pending={r._pending}>
						<span class="ring">↻</span>
						<span>
							{r.title}
							<span class="dim">· {recurrenceLabel(r)} · due {r.next_due}</span>
						</span>
						<span class="row">
							<KeyButton size="sm" title="Make a task for this occurrence" onclick={() => ws.recurringAction(r.id, 'add')}>Add</KeyButton>
							<KeyButton size="sm" variant="primary" title="Mark done now" onclick={() => ws.recurringAction(r.id, 'done')}>Done</KeyButton>
							<KeyButton size="sm" variant="ghost" title="Skip this occurrence" onclick={() => ws.recurringAction(r.id, 'skip')}>Skip</KeyButton>
						</span>
					</li>
				{/each}
			</ul>
		</section>
	{/if}

	{#each groups as g (g.key)}
		<section class="enclosure">
			<header>
				{#if groupBy === 'tag' && g.key}<TagChip tag={g.key} />{:else}{g.label}{/if}
				<span class="count num">{g.tasks.length}</span>
			</header>
			{#if g.tasks.length}
				<ul class="list">
					{#each g.tasks as t (t.id)}<TaskRow task={t} onopen={(x) => (editing = x)} showProject />{/each}
				</ul>
			{:else}
				<p class="empty">{g.key === 'today' ? 'Clear. Nothing due.' : 'Nothing here.'}</p>
			{/if}
		</section>
	{:else}
		<p class="empty">Nothing on the list.</p>
	{/each}

	{#if view.jobs.length}
		<section class="enclosure">
			<header>Job follow-ups due <span class="count num">{view.jobs.length}</span></header>
			<ul class="list">
				{#each view.jobs as j (j.id)}
					<li>
						<span class="jdot"></span>
						<a href="/jobs">{j.company} <span class="dim">· {j.next_action || j.stage}</span></a>
						<span class="num dim">{j.next_action_at?.slice(11, 16)}</span>
					</li>
				{/each}
			</ul>
		</section>
	{/if}

	{#if view.done.length}
		<section class="enclosure">
			<header>Done today <span class="count num">{view.done.length}</span></header>
			<ul class="list">
				{#each view.done as t (t.id)}<TaskRow task={t} onopen={(x) => (editing = x)} showProject />{/each}
			</ul>
		</section>
	{/if}
</div>

{#if editing}<TaskEditor task={editing} onclose={() => (editing = null)} />{/if}

<style>
	.today {
		max-width: 860px;
		margin: 0 auto;
		display: flex;
		flex-direction: column;
		gap: 14px;
	}
	.links {
		display: flex;
		align-items: center;
		flex-wrap: wrap;
		gap: 6px;
	}
	.head {
		display: flex;
		align-items: flex-end;
		gap: 12px;
	}
	.head > div:first-child {
		flex: 1;
	}
	h1 {
		margin: 2px 0 0;
		font-size: var(--fs-xl);
		font-weight: 400;
	}
	.counter {
		display: flex;
		flex-direction: column;
		align-items: center;
		border: var(--rule);
		padding: 4px 12px;
		background: #0b0d08;
		color: var(--green);
		min-width: 70px;
	}
	.counter span:first-child {
		font-size: var(--fs-xl);
		line-height: 1.1;
		text-shadow: 0 0 6px color-mix(in srgb, var(--green) 50%, transparent);
	}
	.counter.done {
		color: var(--slate);
	}
	.counter.done span:first-child {
		text-shadow: none;
	}
	.quick {
		display: flex;
		align-items: center;
		gap: 8px;
		border: var(--rule);
		background: var(--surface);
		padding: 6px 8px;
	}
	.quick input {
		border: 0;
		background: transparent;
	}
	.prompt {
		color: var(--orange);
	}
	.rec .ring {
		color: var(--orange);
	}
	.list > li.rec {
		grid-template-columns: 18px 1fr auto;
	}
	.pending {
		opacity: 0.6;
	}
	.jdot {
		width: 6px;
		height: 6px;
		background: var(--c-job);
	}
</style>
