<script lang="ts">
	import type { Snippet } from 'svelte';

	interface Props {
		title: string;
		onclose: () => void;
		wide?: boolean;
		children: Snippet;
		footer?: Snippet;
	}
	let { title, onclose, wide = false, children, footer }: Props = $props();

	function onkey(e: KeyboardEvent) {
		if (e.key === 'Escape') {
			e.stopPropagation();
			onclose();
		}
	}
</script>

<svelte:window onkeydown={onkey} />

<div class="backdrop" role="presentation" onclick={(e) => e.target === e.currentTarget && onclose()}>
	<div class="modal enclosure" class:wide role="dialog" aria-modal="true" aria-label={title}>
		<header>
			<span class="screw"></span>
			<span>{title}</span>
			<span class="spacer"></span>
			<button class="x" onclick={onclose} aria-label="Close">×</button>
		</header>
		<div class="body">{@render children()}</div>
		{#if footer}<footer>{@render footer()}</footer>{/if}
	</div>
</div>

<style>
	.backdrop {
		position: fixed;
		inset: 0;
		background: rgba(10, 10, 10, 0.6);
		display: grid;
		place-items: start center;
		padding: calc(8vh / var(--ui-scale, 1)) 12px 12px;
		z-index: 50;
		overflow-y: auto;
	}
	.modal {
		width: min(560px, 100%);
		border-color: var(--line-strong);
	}
	.modal.wide {
		width: min(860px, 100%);
	}
	.body {
		padding: 14px;
	}
	footer {
		display: flex;
		gap: 8px;
		justify-content: flex-end;
		padding: 10px 14px;
		border-top: var(--rule);
		background: var(--surface-2);
	}
	.screw {
		width: 7px;
		height: 7px;
		border: 1px solid var(--line-strong);
		background: linear-gradient(135deg, transparent 45%, var(--line-strong) 45% 55%, transparent 55%);
	}
	.x {
		background: none;
		border: 0;
		font-size: 18px;
		line-height: 1;
		cursor: pointer;
		color: var(--fg-dim);
	}
	.x:hover {
		color: var(--orange);
	}
</style>
