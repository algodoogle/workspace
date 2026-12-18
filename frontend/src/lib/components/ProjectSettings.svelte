<script lang="ts">
	/** A project's settings: name, status, tags and its GitHub repository. */
	import { untrack } from 'svelte';
	import { goto } from '$app/navigation';
	import { ws } from '#lib/store.svelte.ts';
	import type { Project } from '#lib/types.ts';
	import { parseGithubRepo } from '#lib/views.ts';
	import KeyButton from './KeyButton.svelte';
	import Modal from './Modal.svelte';
	import TagInput from './TagInput.svelte';

	let { project, onclose }: { project: Project; onclose: () => void } = $props();

	// Edits stay local until Save.
	const p = untrack(() => project);
	let name = $state(p.name);
	let status = $state(p.status);
	let priority = $state(p.priority);
	let nextAction = $state(p.next_action);
	let url = $state(p.url);
	let tags = $state(p.tags.join(' '));
	let link = $state(p.github_repo ? `https://github.com/${p.github_repo}` : '');
	let autoSync = $state(p.github_sync ?? true);
	let error = $state('');

	function save() {
		if (!name.trim()) return;
		const repo = link.trim() ? parseGithubRepo(link) : '';
		if (repo === null) {
			error = "That isn't a GitHub repository link. Use https://github.com/owner/name";
			return;
		}
		ws.update(
			'projects',
			project.id,
			{
				name: name.trim(), status, priority, next_action: nextAction.trim(), url: url.trim(),
				tags: tags.split(/[\s,]+/).map((t) => t.replace(/^#/, '').toLowerCase()).filter(Boolean),
				github_repo: repo, github_sync: autoSync
			},
			'edit project'
		);
		onclose();
	}

	function del() {
		if (confirm(`Delete project "${project.name}"? Its tasks are hidden with it. You can restore it from Settings.`)) {
			ws.remove('projects', project.id, 'delete project');
			onclose();
			goto('/projects');
		}
	}

	function onkey(e: KeyboardEvent) {
		if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) save();
	}
</script>

<Modal title="Project settings" {onclose} wide>
	<!-- svelte-ignore a11y_no_static_element_interactions -->
	<div class="form" onkeydown={onkey}>
		<label><span class="label">Name</span><input type="text" bind:value={name} /></label>
		<label>
			<span class="label">Status</span>
			<select bind:value={status}>
				<option value="active">Active</option><option value="on_hold">On hold</option><option value="done">Done</option>
			</select>
		</label>
		<label>
			<span class="label">Priority</span>
			<select bind:value={priority}>
				<option value="low">Low</option><option value="normal">Normal</option><option value="high">High</option><option value="urgent">Urgent</option>
			</select>
		</label>
		<label><span class="label">Next action</span><input type="text" bind:value={nextAction} /></label>
		<label><span class="label">Link (site, docs)</span><input type="url" bind:value={url} /></label>
		<div class="field">
			<label for="project-tags" class="label">Tags</label>
			<TagInput id="project-tags" bind:value={tags} placeholder="python web" />
		</div>
		<label class="full">
			<span class="label">GitHub repository</span>
			<input type="text" bind:value={link} placeholder="https://github.com/owner/name" autocomplete="off" spellcheck="false" />
		</label>
		<label class="full check">
			<input type="checkbox" bind:checked={autoSync} disabled={!link.trim()} />
			<span>Add new open issues to TODO when this page is opened</span>
		</label>
		{#if error}<p class="full err" role="alert">{error}</p>{/if}
	</div>
	{#snippet footer()}
		<KeyButton variant="danger" onclick={del}>Delete project</KeyButton>
		<span class="spacer"></span>
		<KeyButton onclick={onclose}>Cancel</KeyButton>
		<KeyButton variant="primary" onclick={save}>Save</KeyButton>
	{/snippet}
</Modal>

<style>
	.form {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
		gap: 10px;
	}
	.form > label,
	.field {
		display: flex;
		flex-direction: column;
		gap: 4px;
	}
	.full {
		grid-column: 1 / -1;
	}
	.form > .check {
		flex-direction: row;
		align-items: center;
		gap: 8px;
	}
	.check input {
		width: auto;
		margin: 0;
		accent-color: var(--orange);
	}
	.err {
		color: var(--pink);
		margin: 0;
	}
</style>
