<script lang="ts">
	import { untrack } from 'svelte';
	import { page } from '$app/state';
	import IdeaList from '#lib/components/IdeaList.svelte';
	import KanbanBoard from '#lib/components/KanbanBoard.svelte';
	import KeyButton from '#lib/components/KeyButton.svelte';
	import MarkdownView from '#lib/components/MarkdownView.svelte';
	import ProjectSettings from '#lib/components/ProjectSettings.svelte';
	import TaskEditor from '#lib/components/TaskEditor.svelte';
	import { ws } from '#lib/store.svelte.ts';
	import type { Project, Task } from '#lib/types.ts';

	const id = $derived(Number(page.params.id));
	const project = $derived(ws.data.projects[id] as Project | undefined);
	let tab = $state<'board' | 'ideas' | 'about'>('board');
	let editing = $state<Task | null>(null);
	let editAbout = $state(false);
	let draft = $state('');
	let settings = $state(false);

	// GitHub: check for new issues when the page opens (or the repository changes).
	let gh = $state<{ busy: boolean; error: string; at: string | null }>({ busy: false, error: '', at: null });
	const autoSync = $derived(project && id > 0 && ws.online && project.github_repo && project.github_sync ? `${id} ${project.github_repo}` : '');
	$effect(() => {
		void id;
		untrack(() => (gh = { busy: false, error: '', at: null }));
		if (autoSync) untrack(() => syncIssues(true));
	});

	async function syncIssues(auto = false) {
		const target = id;
		gh.busy = true;
		let error = '';
		let at = gh.at;
		try {
			const res = await ws.syncGithub(target, auto);
			at = res.synced_at;
			if (res.added) ws.notify(`Added ${res.added} GitHub issue(s) to TODO`);
			else if (!auto) ws.notify('No new GitHub issues');
		} catch (e: any) {
			error = e?.message ?? 'Sync failed';
		}
		if (target === id) gh = { busy: false, error, at };
	}
	const clock = (utc: string) => new Date(`${utc}Z`).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });

	const ideaCount = $derived(Object.values(ws.data.ideas).filter((i) => i.project_id === id && i.status === 'open').length);

	function startEdit() {
		draft = project?.description_md ?? '';
		editAbout = true;
	}
	function saveAbout() {
		if (project) ws.update('projects', project.id, { description_md: draft }, 'edit project');
		editAbout = false;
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
			<KeyButton size="sm" onclick={() => (settings = true)} title="Project settings">⚙ Settings</KeyButton>
			<KeyButton size="sm" variant="primary" onclick={() => (editing = { project_id: id } as Task)}>+ Task</KeyButton>
		</div>
	</div>

	{#if project.github_repo}
		<div class="github">
			<span class="label">GitHub</span>
			<a href="https://github.com/{project.github_repo}" target="_blank" rel="noreferrer">{project.github_repo}</a>
			{#if gh.error}<span class="err">{gh.error}</span>{:else if gh.at}<span class="dim">issues checked {clock(gh.at)}</span>{/if}
			<KeyButton size="sm" variant="ghost" onclick={() => syncIssues()} disabled={gh.busy || id < 0}>{gh.busy ? 'Checking…' : 'Sync issues'}</KeyButton>
		</div>
	{/if}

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
					<label class="full"><span class="label">Description (markdown)</span><textarea rows="18" bind:value={draft}></textarea></label>
					<div class="row full">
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
{#if settings && project}<ProjectSettings {project} onclose={() => (settings = false)} />{/if}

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
	.github {
		display: flex;
		align-items: center;
		gap: 10px;
		flex-wrap: wrap;
		margin-bottom: 10px;
		font-size: var(--fs-sm);
	}
	.err {
		color: var(--pink);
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
