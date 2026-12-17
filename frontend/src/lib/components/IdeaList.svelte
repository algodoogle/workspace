<script lang="ts">
	import { ws } from '#lib/store.svelte.ts';
	import type { Idea } from '#lib/types.ts';
	import { openIdeas, parseTags } from '#lib/views.ts';
	import KeyButton from './KeyButton.svelte';
	import MarkdownView from './MarkdownView.svelte';
	import Modal from './Modal.svelte';
	import TagChip from './TagChip.svelte';

	let { projectId = null }: { projectId?: number | null } = $props();

	let draft = $state('');
	let showArchived = $state(false);
	let editing = $state<Idea | null>(null);
	let editText = $state('');
	let promoting = $state<Idea | null>(null);
	let target = $state<'project_task' | 'life_task' | 'job_task' | 'project' | 'job'>('life_task');
	let targetProject = $state<number | null>(null);

	const ideas = $derived(openIdeas(Object.values(ws.data.ideas), projectId));
	const archived = $derived(
		Object.values(ws.data.ideas).filter((i) => i.project_id === projectId && i.status !== 'open').sort((a, b) => b.id - a.id)
	);
	const projects = $derived(Object.values(ws.data.projects).filter((p) => p.status !== 'done'));

	function capture(e: SubmitEvent) {
		e.preventDefault();
		const body = draft.trim();
		if (!body) return;
		ws.create('ideas', { body_md: body, tags: parseTags(body).tags, project_id: projectId }, 'capture idea');
		draft = '';
	}

	function startPromote(idea: Idea) {
		promoting = idea;
		target = projectId ? 'project_task' : 'life_task';
		targetProject = projectId;
	}

	function promote() {
		if (!promoting) return;
		if (target === 'project_task' && !targetProject) {
			ws.notify('Pick a project', 'warn');
			return;
		}
		ws.promoteIdea(promoting.id, { target, project_id: target === 'project_task' ? targetProject : null });
		ws.notify('Promoted');
		promoting = null;
	}

	function saveEdit() {
		if (editing && editText.trim()) ws.update('ideas', editing.id, { body_md: editText, tags: parseTags(editText).tags }, 'edit idea');
		editing = null;
	}

	function onkey(e: KeyboardEvent) {
		if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) (e.currentTarget as HTMLFormElement).requestSubmit();
	}
</script>

<div class="ideas">
	<form class="capture enclosure" onsubmit={capture}>
		<header>
			<span class="q">"</span>
			{projectId ? 'Project scratchpad' : 'Idea inbox'}
			<span class="spacer"></span>
			<span class="dim">markdown · ```code``` · #tags · Ctrl+↵</span>
		</header>
		<!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
		<textarea
			bind:value={draft}
			rows="4"
			spellcheck="false"
			placeholder={projectId ? 'Architecture notes, rough thoughts…' : 'New project idea, life reminder, career lead…'}
			onkeydown={onkey}
		></textarea>
		<div class="row actions">
			<span class="spacer"></span>
			<KeyButton type="submit" variant="primary" size="sm">Save idea</KeyButton>
		</div>
	</form>

	{#each ideas as idea (idea.id)}
		<article class="idea enclosure" class:pending={idea._pending}>
			<header>
				<span class="num dim">idea {idea.id > 0 ? idea.id : '…'}</span>
				{#if idea.origin === 'claude'}<span class="cc">CC</span>{/if}
				{#each idea.tags as tag (tag)}<TagChip {tag} />{/each}
				<span class="spacer"></span>
				<KeyButton size="sm" variant="ghost" onclick={() => ((editing = idea), (editText = idea.body_md))}>Edit</KeyButton>
				<KeyButton size="sm" variant="ghost" onclick={() => ws.update('ideas', idea.id, { status: 'archived' }, 'archive idea')}>Archive</KeyButton>
				<KeyButton size="sm" onclick={() => startPromote(idea)}>Promote →</KeyButton>
			</header>
			<div class="body"><MarkdownView source={idea.body_md} /></div>
		</article>
	{:else}
		<p class="empty">No open ideas.</p>
	{/each}

	{#if archived.length}
		<KeyButton size="sm" led active={showArchived} onclick={() => (showArchived = !showArchived)}>
			Promoted / archived ({archived.length})
		</KeyButton>
		{#if showArchived}
			<ul class="list enclosure">
				{#each archived as idea (idea.id)}
					<li>
						<span class="dim">{idea.status === 'promoted' ? '→' : '×'}</span>
						<span class="dim">{idea.body_md.split('\n')[0].slice(0, 120)}</span>
						<span class="row">
							<span class="label">{idea.status}{idea.promoted_to_type ? ` · ${idea.promoted_to_type} ${idea.promoted_to_id}` : ''}</span>
							{#if idea.status === 'archived'}
								<KeyButton size="sm" variant="ghost" onclick={() => ws.update('ideas', idea.id, { status: 'open' }, 'restore idea')}>Restore</KeyButton>
							{/if}
						</span>
					</li>
				{/each}
			</ul>
		{/if}
	{/if}
</div>

{#if editing}
	<Modal title="Edit idea" onclose={() => (editing = null)} wide>
		<textarea bind:value={editText} rows="14" spellcheck="false"></textarea>
		{#snippet footer()}
			<KeyButton variant="danger" onclick={() => { if (editing && confirm('Delete idea?')) { ws.remove('ideas', editing.id, 'delete idea'); editing = null; } }}>Delete</KeyButton>
			<span class="spacer"></span>
			<KeyButton onclick={() => (editing = null)}>Cancel</KeyButton>
			<KeyButton variant="primary" onclick={saveEdit}>Save</KeyButton>
		{/snippet}
	</Modal>
{/if}

{#if promoting}
	<Modal title="Promote idea" onclose={() => (promoting = null)}>
		<div class="stack">
			<p class="dim">{promoting.body_md.split('\n')[0].slice(0, 140)}</p>
			<div class="targets">
				<KeyButton size="sm" led active={target === 'project_task'} onclick={() => (target = 'project_task')}>Board subtask</KeyButton>
				<KeyButton size="sm" led active={target === 'life_task'} onclick={() => (target = 'life_task')}>Life task</KeyButton>
				<KeyButton size="sm" led active={target === 'job_task'} onclick={() => (target = 'job_task')}>Job task</KeyButton>
				<KeyButton size="sm" led active={target === 'project'} onclick={() => (target = 'project')}>New project</KeyButton>
				<KeyButton size="sm" led active={target === 'job'} onclick={() => (target = 'job')}>Job lead</KeyButton>
			</div>
			{#if target === 'project_task'}
				<label class="stack">
					<span class="label">Project</span>
					<select bind:value={targetProject}>
						<option value={null}>Choose…</option>
						{#each projects as p (p.id)}<option value={p.id}>{p.name}</option>{/each}
					</select>
				</label>
			{/if}
			<p class="dim small">The first line becomes the title; the full note becomes the description.</p>
		</div>
		{#snippet footer()}
			<KeyButton onclick={() => (promoting = null)}>Cancel</KeyButton>
			<KeyButton variant="primary" onclick={promote}>Promote</KeyButton>
		{/snippet}
	</Modal>
{/if}

<style>
	.ideas {
		display: flex;
		flex-direction: column;
		gap: 10px;
		max-width: 900px;
	}
	.capture textarea {
		border: 0;
		border-bottom: var(--rule);
		min-height: 90px;
	}
	.actions {
		padding: 6px 8px;
	}
	.q {
		color: var(--c-idea);
		font-size: 16px;
		line-height: 0;
	}
	.idea {
		border-left: 2px solid var(--c-idea);
	}
	.idea.pending {
		opacity: 0.7;
	}
	.body {
		padding: 6px 12px 10px;
	}
	.cc {
		font-size: 9px;
		border: 1px solid var(--purple);
		color: var(--purple);
		padding: 0 3px;
		letter-spacing: 0;
	}
	.targets {
		display: flex;
		gap: 6px;
		flex-wrap: wrap;
	}
	.small {
		font-size: var(--fs-xs);
	}
	textarea {
		width: 100%;
	}
</style>
