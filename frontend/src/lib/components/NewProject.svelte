<script lang="ts">
	/** New project: just a name, or a GitHub link to import its README and open issues. */
	import { goto } from '$app/navigation';
	import { ws } from '#lib/store.svelte.ts';
	import { parseGithubRepo } from '#lib/views.ts';
	import KeyButton from './KeyButton.svelte';
	import Modal from './Modal.svelte';

	let { onclose }: { onclose: () => void } = $props();

	let name = $state('');
	let link = $state('');
	let busy = $state(false);
	let error = $state('');
	const repo = $derived(parseGithubRepo(link));

	async function save(e?: SubmitEvent) {
		e?.preventDefault();
		if (busy) return;
		error = '';
		if (!link.trim()) {
			if (!name.trim()) return;
			ws.createProject(name.trim());
			onclose();
			return;
		}
		if (!repo) {
			error = "That isn't a GitHub repository link. Use https://github.com/owner/name";
			return;
		}
		busy = true;
		try {
			const { project, added } = await ws.importGithub(repo, name.trim());
			ws.notify(`Imported ${project.github_repo}: ${added} open issue(s)`);
			onclose();
			goto(`/projects/${project.id}`);
		} catch (err: any) {
			error = err?.message ?? 'Import failed';
		} finally {
			busy = false;
		}
	}
</script>

<Modal title="New project" {onclose}>
	<form id="new-project" class="stack" onsubmit={save}>
		<label class="stack">
			<span class="label">Name</span>
			<!-- svelte-ignore a11y_autofocus -->
			<input type="text" bind:value={name} autofocus placeholder={repo ? repo.split('/')[1] : ''} />
		</label>
		<label class="stack">
			<span class="label">GitHub link (optional)</span>
			<input type="text" bind:value={link} placeholder="https://github.com/owner/name" autocomplete="off" spellcheck="false" />
		</label>
		<p class="dim">With a link, the README becomes the About page and every open issue becomes a TODO card.</p>
		{#if error}<p class="err" role="alert">{error}</p>{/if}
		<!-- Lets Enter submit; the visible button is in the footer, outside this form. -->
		<button type="submit" hidden aria-label="Create"></button>
	</form>
	{#snippet footer()}
		<KeyButton onclick={onclose}>Cancel</KeyButton>
		<KeyButton variant="primary" onclick={() => save()} disabled={busy || (!name.trim() && !link.trim())}>
			{busy ? 'Importing…' : link.trim() ? 'Import' : 'Create'}
		</KeyButton>
	{/snippet}
</Modal>

<style>
	p {
		margin: 0;
	}
	.err {
		color: var(--pink);
	}
</style>
