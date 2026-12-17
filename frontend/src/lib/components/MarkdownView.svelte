<script lang="ts">
	import { renderMarkdown } from '#lib/markdown.ts';

	let { source, compact = false }: { source: string; compact?: boolean } = $props();
	const html = $derived(renderMarkdown(source ?? ''));
</script>

<div class="md" class:compact>{@html html}</div>

<style>
	.compact :global(p) {
		margin: 0.2em 0;
	}
</style>
