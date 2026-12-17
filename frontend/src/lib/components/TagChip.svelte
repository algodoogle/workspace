<script lang="ts">
	import { tagDomain } from '#lib/views.ts';

	let { tag, domain }: { tag: string; domain?: string | null } = $props();
	const d = $derived(domain ?? tagDomain(tag));
</script>

<span class="chip {d ?? ''}">#{tag}</span>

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
