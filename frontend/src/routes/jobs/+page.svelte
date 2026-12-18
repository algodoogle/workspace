<script lang="ts">
	import { dndzone, type DndEvent } from 'svelte-dnd-action';
	import KeyButton from '#lib/components/KeyButton.svelte';
	import MarkdownView from '#lib/components/MarkdownView.svelte';
	import Modal from '#lib/components/Modal.svelte';
	import TaskEditor from '#lib/components/TaskEditor.svelte';
	import TaskRow from '#lib/components/TaskRow.svelte';
	import { localDate, ws } from '#lib/store.svelte.ts';
	import { STAGES, type Job, type JobStage, type Task } from '#lib/types.ts';
	import { jobTasks, PRIO } from '#lib/views.ts';

	const today = localDate();
	let editingJob = $state<Partial<Job> | null>(null);
	let editingTask = $state<Task | null>(null);
	let newTask = $state(false);
	let showNotes = $state(false);

	const jobs = $derived(Object.values(ws.data.jobs));
	const byStage = $derived(
		Object.fromEntries(
			STAGES.map((s) => [
				s.key,
				jobs.filter((j) => j.stage === s.key).sort((a, b) => PRIO[a.priority] - PRIO[b.priority] || a.position - b.position || b.id - a.id)
			])
		) as Record<JobStage, Job[]>
	);
	const tasks = $derived(jobTasks(Object.values(ws.data.tasks)));

	// Local copy while dragging (the dnd library inserts a shadow item).
	let dragItems = $state<Record<JobStage, Job[]> | null>(null);
	const lanes = $derived(dragItems ?? byStage);

	function setStage(job: Job, stage: JobStage) {
		const patch: Partial<Job> = { stage };
		if (stage === 'applied' && !job.applied_at) patch.applied_at = today;
		ws.update('jobs', job.id, patch, `${job.company} → ${STAGES.find((s) => s.key === stage)?.label}`);
	}

	function shift(job: Job, dir: -1 | 1) {
		const next = STAGES[STAGES.findIndex((s) => s.key === job.stage) + dir];
		if (next) setStage(job, next.key);
	}

	function consider(stage: JobStage, e: CustomEvent<DndEvent<Job>>) {
		dragItems = { ...lanes, [stage]: e.detail.items };
	}

	/** Dropping a card sets its stage. The order inside a stage stays by priority. */
	function finalize(stage: JobStage, e: CustomEvent<DndEvent<Job>>) {
		const job = ws.data.jobs[Number(e.detail.info.id)];
		if (job && job.stage !== stage && e.detail.items.some((j) => j.id === job.id)) setStage(job, stage);
		dragItems = { ...lanes, [stage]: e.detail.items };
		// Clear the drag copy once both source and target zones have finalized.
		queueMicrotask(() => (dragItems = null));
	}

	function save() {
		const j = editingJob;
		if (!j || !j.company?.trim()) return;
		const body: Partial<Job> = {
			company: j.company.trim(), role: j.role ?? '', url: j.url ?? '', stage: j.stage ?? 'new', priority: j.priority ?? 'normal',
			next_action: j.next_action ?? '', next_action_at: j.next_action_at ? `${j.next_action_at}`.slice(0, 16) + ':00' : null,
			applied_at: j.applied_at || null, contact: j.contact ?? '', notes_md: j.notes_md ?? '', tags: j.tags ?? ['job']
		};
		if (j.id) ws.update('jobs', j.id, body, `edit ${body.company}`);
		else ws.create('jobs', body, `add ${body.company}`);
		editingJob = null;
	}

	function del() {
		const j = editingJob;
		if (j?.id && confirm(`Delete ${j.company}?`)) {
			ws.remove('jobs', j.id, 'delete job');
			editingJob = null;
		}
	}
</script>

<div class="head">
	<div class="label">Job search pipeline</div>
	<span class="spacer"></span>
	<KeyButton size="sm" onclick={() => (newTask = true)}>+ Job task</KeyButton>
	<KeyButton size="sm" variant="primary" onclick={() => (editingJob = { stage: 'new', priority: 'normal', tags: ['job'] })}>+ Job</KeyButton>
</div>

<div class="pipeline">
	{#each STAGES as s, i (s.key)}
		<section class="enclosure stage {s.key}" id={s.key}>
			<header>
				<span class="lamp"></span>{s.label}
				<span class="count num">{lanes[s.key].length}</span>
			</header>
			<ul
				class="cards"
				use:dndzone={{ items: lanes[s.key], flipDurationMs: 120, type: 'job', dropTargetStyle: {} }}
				onconsider={(e) => consider(s.key, e)}
				onfinalize={(e) => finalize(s.key, e)}
			>
				{#each lanes[s.key] as job (job.id)}
					<li class="card prio-{job.priority}" class:pending={job._pending}>
						<button class="open" onclick={() => (editingJob = { ...job, next_action_at: job.next_action_at?.slice(0, 16) ?? null })}>
							<!-- Fills the button: the dnd library ignores drags that start on a <button> itself. -->
							<span class="face">
								<span class="company">{job.company}</span>
								{#if job.role}<span class="role">{job.role}</span>{/if}
								{#if job.next_action}
									<span class="next" class:due={job.next_action_at && job.next_action_at.slice(0, 10) <= today}>
										› {job.next_action}{job.next_action_at ? ` · ${job.next_action_at.slice(5, 16).replace('T', ' ')}` : ''}
									</span>
								{/if}
								{#if job.applied_at}<span class="dim num small">applied {job.applied_at}</span>{/if}
							</span>
						</button>
						<div class="shift">
							<button disabled={i === 0} onclick={() => shift(job, -1)} aria-label="Previous stage">‹</button>
							{#if job.url}<a href={job.url} target="_blank" rel="noreferrer" title="Open listing">↗</a>{/if}
							<button disabled={i === STAGES.length - 1} onclick={() => shift(job, 1)} aria-label="Next stage">›</button>
						</div>
					</li>
				{/each}
			</ul>
		</section>
	{/each}
</div>

<section class="enclosure tasks">
	<header>Standalone job tasks <span class="count num">{tasks.length}</span></header>
	{#if tasks.length}
		<ul class="list">
			{#each tasks as t (t.id)}<TaskRow task={t} onopen={(x) => (editingTask = x)} />{/each}
		</ul>
	{:else}
		<p class="empty">e.g. "Update CV", "Apply for the role at …"</p>
	{/if}
</section>

{#if editingJob}
	<Modal title={editingJob.id ? editingJob.company ?? 'Job' : 'New job'} onclose={() => (editingJob = null)} wide>
		<div class="form">
			<label><span class="label">Company</span><input type="text" bind:value={editingJob.company} /></label>
			<label><span class="label">Role</span><input type="text" bind:value={editingJob.role} /></label>
			<label>
				<span class="label">Stage</span>
				<select bind:value={editingJob.stage}>{#each STAGES as s (s.key)}<option value={s.key}>{s.label}</option>{/each}</select>
			</label>
			<label>
				<span class="label">Priority</span>
				<select bind:value={editingJob.priority}>
					<option value="low">Low</option><option value="normal">Normal</option><option value="high">High</option><option value="urgent">Urgent</option>
				</select>
			</label>
			<label><span class="label">Next action</span><input type="text" bind:value={editingJob.next_action} placeholder="Follow up with recruiter" /></label>
			<label><span class="label">Next action at</span><input type="datetime-local" bind:value={editingJob.next_action_at} /></label>
			<label><span class="label">Applied on</span><input type="date" bind:value={editingJob.applied_at} /></label>
			<label><span class="label">Contact</span><input type="text" bind:value={editingJob.contact} /></label>
			<label class="full"><span class="label">Listing URL</span><input type="url" bind:value={editingJob.url} /></label>
			<div class="full">
				<div class="row">
					<span class="label">Notes (markdown)</span><span class="spacer"></span>
					<KeyButton size="sm" led active={showNotes} onclick={() => (showNotes = !showNotes)}>Preview</KeyButton>
				</div>
				{#if showNotes}
					<div class="preview"><MarkdownView source={editingJob.notes_md || '_No notes._'} /></div>
				{:else}
					<textarea rows="8" bind:value={editingJob.notes_md}></textarea>
				{/if}
			</div>
		</div>
		{#snippet footer()}
			{#if editingJob?.id}<KeyButton variant="danger" onclick={del}>Delete</KeyButton>{/if}
			<span class="spacer"></span>
			<KeyButton onclick={() => (editingJob = null)}>Cancel</KeyButton>
			<KeyButton variant="primary" onclick={save}>Save</KeyButton>
		{/snippet}
	</Modal>
{/if}

{#if editingTask}<TaskEditor task={editingTask} onclose={() => (editingTask = null)} />{/if}
{#if newTask}<TaskEditor defaults={{ domain: 'job', tags: ['job'] }} onclose={() => (newTask = false)} />{/if}

<style>
	.head {
		display: flex;
		align-items: center;
		gap: 8px;
		margin-bottom: 12px;
	}
	.pipeline {
		display: grid;
		grid-template-columns: repeat(5, minmax(200px, 1fr));
		gap: 10px;
		overflow-x: auto;
		align-items: start;
		margin-bottom: 14px;
	}
	.lamp {
		width: 6px;
		height: 6px;
		background: var(--c-job);
	}
	.interview .lamp {
		background: var(--orange);
		box-shadow: 0 0 6px var(--orange);
	}
	.closed .lamp {
		background: var(--c-muted);
	}
	.cards {
		list-style: none;
		margin: 0;
		padding: 8px;
		display: flex;
		flex-direction: column;
		gap: 6px;
		min-height: 60px;
	}
	.card {
		border: var(--rule);
		border-left: 2px solid var(--c-job);
		background: var(--surface-2);
	}
	.closed .card {
		border-left-color: var(--c-muted);
		opacity: 0.75;
	}
	.card.prio-urgent {
		border-left-color: var(--orange);
	}
	.card.pending {
		opacity: 0.7;
	}
	.open {
		display: block;
		width: 100%;
		background: none;
		border: 0;
		padding: 0;
		text-align: left;
		cursor: grab;
	}
	.face {
		display: flex;
		flex-direction: column;
		gap: 2px;
		padding: 7px 9px;
	}
	.open:hover .company {
		color: var(--orange);
	}
	.company {
		font-weight: 700;
	}
	.role {
		color: var(--fg-dim);
		font-size: var(--fs-sm);
	}
	.next {
		font-size: var(--fs-xs);
		color: var(--cyan);
	}
	.next.due {
		color: var(--orange);
	}
	.small {
		font-size: var(--fs-xs);
	}
	.shift {
		display: flex;
		border-top: var(--rule);
	}
	.shift button,
	.shift a {
		flex: 1;
		background: none;
		border: 0;
		border-right: var(--rule);
		padding: 2px 0;
		cursor: pointer;
		color: var(--fg-dim);
		text-align: center;
	}
	.shift > :last-child {
		border-right: 0;
	}
	.shift button:hover:not(:disabled),
	.shift a:hover {
		color: var(--orange);
		background: var(--surface);
	}
	.shift button:disabled {
		opacity: 0.25;
		cursor: default;
	}
	.form {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
		gap: 10px;
	}
	.form label {
		display: flex;
		flex-direction: column;
		gap: 4px;
	}
	.full {
		grid-column: 1 / -1;
	}
	.preview {
		border: var(--rule);
		padding: 8px 12px;
		background: var(--surface-2);
		margin-top: 4px;
	}
	.tasks {
		max-width: 900px;
	}
</style>
