<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import IdeaList from '#lib/components/IdeaList.svelte';
	import KanbanBoard from '#lib/components/KanbanBoard.svelte';
	import KeyButton from '#lib/components/KeyButton.svelte';
	import MarkdownView from '#lib/components/MarkdownView.svelte';
	import TaskEditor from '#lib/components/TaskEditor.svelte';
	import { ws } from '#lib/store.svelte.ts';
	import type { Project, Task } from '#lib/types.ts';

	const id = $derived(Number(page.params.id));
	const project = $derived(ws.data.projects[id] as Project | undefined);
	let tab = $state<'board' | 'ideas' | 'about'>('board');
	let editing = $state<Task | null>(null);
	let editAbout = $state(false);
	let draft = $state<Partial<Project>>({});

	const ideaCount = $derived(Object.values(ws.data.ideas).filter((i) => i.project_id === id && i.status === 'open').length);

	function startEdit() {
		if (!project) return;
		draft = { name: project.name, description_md: project.description_md, status: project.status, priority: project.priority,
			next_action: project.next_action, url: project.url, tags: [...project.tags] };
		editAbout = true;
	}
	function saveAbout() {
		if (!project) return;
		ws.update('projects', project.id, { ...draft, tags: (draft.tags ?? []).map((t) => t.trim()).filter(Boolean) }, `edit project`);
		editAbout = false;
	}
	function del() {
		if (project && confirm(`Delete project "${project.name}"? Its tasks stay in the database but are hidden.`)) {
			ws.remove('projects', project.id, 'delete project');
			goto('/');
		}
	}
	function setNext() {
		if (!project) return;
		const next = prompt('Next action', project.next_action);
		if (next !== null) ws.update('projects', project.id, { next_action: next.trim() }, 'set next action');
	}
</script>

{#if !project}
	<p class="dim">Project not found (it may still be syncing). <a href="/">Back</a></p>
{:else}
	<div class="head">
		<div>
			<div class="label"><a href="/">Portfolio</a> / project #{project.id > 0 ? project.id : '…'}</div>
			<h1>{project.name}</h1>
			<button class="next" onclick={setNext}>
				<span class="label">Next ›</span>
				{project.next_action || 'set a next action'}
			</button>
		</div>
		<span class="spacer"></span>
		<div class="tabs">
			<KeyButton size="sm" led active={tab === 'board'} onclick={() => (tab = 'board')}>Board</KeyButton>
			<KeyButton size="sm" led active={tab === 'ideas'} onclick={() => (tab = 'ideas')}>Ideas / notes {ideaCount || ''}</KeyButton>
			<KeyButton size="sm" led active={tab === 'about'} onclick={() => (tab = 'about')}>About</KeyButton>
			<KeyButton size="sm" variant="primary" onclick={() => (editing = { project_id: id } as Task)}>+ Task</KeyButton>
		</div>
	</div>

	{#if tab === 'board'}
		<KanbanBoard projectId={id} onopen={(t) => (editing = t)} />
	{:else if tab === 'ideas'}
		<IdeaList projectId={id} />
	{:else}
		<section class="enclosure about">
			<header>
				About
				<span class="spacer"></span>
				{#if !editAbout}<KeyButton size="sm" onclick={startEdit}>Edit</KeyButton>{/if}
			</header>
			{#if editAbout}
				<div class="form">
					<label><span class="label">Name</span><input type="text" bind:value={draft.name} /></label>
					<label>
						<span class="label">Status</span>
						<select bind:value={draft.status}>
							<option value="active">Active</option><option value="on_hold">On hold</option><option value="done">Done</option>
						</select>
					</label>
					<label>
						<span class="label">Priority</span>
						<select bind:value={draft.priority}>
							<option value="low">Low</option><option value="normal">Normal</option><option value="high">High</option><option value="urgent">Urgent</option>
						</select>
					</label>
					<label><span class="label">Next action</span><input type="text" bind:value={draft.next_action} /></label>
					<label><span class="label">Link (repo, site)</span><input type="url" bind:value={draft.url} /></label>
					<label>
						<span class="label">Tags</span>
						<input type="text" value={(draft.tags ?? []).join(' ')} oninput={(e) => (draft.tags = e.currentTarget.value.split(/\s+/))} />
					</label>
					<label class="full"><span class="label">Description (markdown)</span><textarea rows="12" bind:value={draft.description_md}></textarea></label>
					<div class="row full">
						<KeyButton variant="danger" onclick={del}>Delete project</KeyButton>
						<span class="spacer"></span>
						<KeyButton onclick={() => (editAbout = false)}>Cancel</KeyButton>
						<KeyButton variant="primary" onclick={saveAbout}>Save</KeyButton>
					</div>
				</div>
			{:else}
				<div class="pad">
					<div class="row meta">
						<span class="label">Status</span> <span>{project.status}</span>
						<span class="label">Priority</span> <span>{project.priority}</span>
						{#if project.url}<a href={project.url} target="_blank" rel="noreferrer">{project.url}</a>{/if}
					</div>
					<MarkdownView source={project.description_md || '_No description._'} />
				</div>
			{/if}
		</section>
	{/if}
{/if}

{#if editing}<TaskEditor task={editing.id ? editing : null} defaults={editing.id ? {} : { project_id: id, domain: 'project' }} onclose={() => (editing = null)} />{/if}

<style>
	.head {
		display: flex;
		align-items: flex-end;
		gap: 12px;
		margin-bottom: 14px;
		flex-wrap: wrap;
	}
	h1 {
		margin: 2px 0 4px;
		font-size: var(--fs-xl);
		font-weight: 400;
		color: var(--c-project);
	}
	.next {
		background: none;
		border: 0;
		padding: 0;
		cursor: pointer;
		color: var(--fg-dim);
		text-align: left;
	}
	.next:hover {
		color: var(--orange);
	}
	.tabs {
		display: flex;
		gap: 6px;
		flex-wrap: wrap;
	}
	.about {
		max-width: 900px;
	}
	.pad {
		padding: 12px 14px;
	}
	.meta {
		gap: 10px;
		margin-bottom: 8px;
		flex-wrap: wrap;
	}
	.form {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
		gap: 10px;
		padding: 14px;
	}
	.form label {
		display: flex;
		flex-direction: column;
		gap: 4px;
	}
	.full {
		grid-column: 1 / -1;
	}
</style>
