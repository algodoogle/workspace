<script lang="ts">
	/** Recently deleted items, each with a Restore button. */
	import { ws } from '#lib/store.svelte.ts';
	import type { DeletedItem } from '#lib/types.ts';
	import KeyButton from './KeyButton.svelte';

	const KIND: Record<DeletedItem['entity'], string> = {
		projects: 'Project', columns: 'Column', tasks: 'Task', jobs: 'Job', recurring: 'Recurring', ideas: 'Idea', triage: 'Email'
	};

	let items = $state<DeletedItem[] | null>(null);
	let failed = $state(false);
	let busy = $state(false);

	// Reload whenever the workspace changes (a delete or restore here or elsewhere).
	$effect(() => {
		void ws.rev;
		ws.deletedItems().then(
			(r) => ((items = r), (failed = false)),
			() => (failed = true)
		);
	});

	async function restore(item: DeletedItem) {
		busy = true;
		try {
			await ws.restoreDeleted(item);
			ws.notify(`Restored "${item.title}"`);
		} catch (e: any) {
			ws.notify(e?.message ?? 'Restore failed', 'err');
		} finally {
			busy = false;
		}
	}

	const when = (utc: string) => new Date(`${utc}Z`).toLocaleString([], { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
</script>

<section class="enclosure">
	<header>Recently deleted {#if items}<span class="count num">{items.length}</span>{/if}</header>
	{#if failed}
		<p class="empty">Can't load this list without a connection to the server.</p>
	{:else if items?.length}
		<ul class="list">
			{#each items as item (`${item.entity}-${item.id}`)}
				<li>
					<span class="label">{KIND[item.entity]}</span>
					<span>{item.title} <span class="dim">{item.project ? `· ${item.project} ` : ''}· {when(item.deleted_at)}</span></span>
					<KeyButton size="sm" disabled={busy} onclick={() => restore(item)}>Restore</KeyButton>
				</li>
			{/each}
		</ul>
	{:else if items}
		<p class="empty">Nothing deleted.</p>
	{/if}
</section>

<style>
	.list {
		max-height: 340px;
		overflow-y: auto;
	}
	.list > li {
		grid-template-columns: 90px 1fr auto;
	}
</style>
