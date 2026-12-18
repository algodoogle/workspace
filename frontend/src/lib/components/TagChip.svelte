<script lang="ts">
	import { ws } from '#lib/store.svelte.ts';
	import { TAG_PALETTE, tagDomain, tagKey } from '#lib/views.ts';

	interface Props {
		tag: string;
		domain?: string | null;
		/** Just the label, for use inside another button. Otherwise a click opens the tag's window. */
		plain?: boolean;
	}
	let { tag, domain, plain = false }: Props = $props();
	const d = $derived(domain ?? tagDomain(tag));
	const chosen = $derived(ws.tagColors[tagKey(tag)]);
	const color = $derived(chosen ? (TAG_PALETTE[chosen] ?? chosen) : undefined);
</script>

{#if plain}
	<span class="chip {d ?? ''}" style:color>#{tag}</span>
{:else}
	<button type="button" class="chip {d ?? ''}" style:color title="Show everything tagged #{tag}" onclick={() => (ws.openTag = tagKey(tag))}>#{tag}</button>
{/if}

<style>
	.chip {
		font-family: var(--font-mono);
		font-size: var(--fs-xs);
		color: var(--fg-dim);
		white-space: nowrap;
		margin-left: 6px;
	}
	.chip:first-child {
		margin-left: 0;
	}
	button.chip {
		background: none;
		border: 0;
		padding: 0;
		letter-spacing: inherit;
		cursor: pointer;
	}
	button.chip:hover {
		text-decoration: underline;
	}
	.job {
		color: var(--c-job);
	}
	.life {
		color: var(--c-life);
	}
	.project {
		color: var(--c-project);
	}
	.idea {
		color: var(--c-idea);
	}
	.muted {
		color: var(--c-muted);
	}
</style>
