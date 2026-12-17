<script lang="ts">
	import type { Snippet } from 'svelte';

	interface Props {
		variant?: 'default' | 'primary' | 'ghost' | 'danger';
		size?: 'sm' | 'md';
		/** Lights the LED: a pressed / on state. */
		active?: boolean;
		led?: boolean;
		kbd?: string;
		title?: string;
		type?: 'button' | 'submit';
		disabled?: boolean;
		href?: string;
		onclick?: (e: MouseEvent) => void;
		children: Snippet;
	}
	let { variant = 'default', size = 'md', active = false, led = false, kbd, title, type = 'button', disabled = false, href, onclick, children }: Props = $props();
</script>

{#if href}
	<a class="key {variant} {size}" class:active {href} {title} aria-current={active ? 'page' : undefined}>
		{#if led}<span class="led" class:on={active}></span>{/if}
		<span class="cap">{@render children()}</span>
		{#if kbd}<span class="kbd">{kbd}</span>{/if}
	</a>
{:else}
	<button class="key {variant} {size}" class:active {type} {title} {disabled} {onclick} aria-pressed={led ? active : undefined}>
		{#if led}<span class="led" class:on={active}></span>{/if}
		<span class="cap">{@render children()}</span>
		{#if kbd}<span class="kbd">{kbd}</span>{/if}
	</button>
{/if}

<style>
	.key {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		height: 30px;
		padding: 0 10px;
		background: var(--key-face);
		border: 1px solid var(--line-strong);
		border-bottom-width: 3px;
		border-bottom-color: var(--key-edge);
		color: var(--fg);
		font-size: var(--fs-xs);
		text-transform: uppercase;
		letter-spacing: 0.1em;
		cursor: pointer;
		user-select: none;
		white-space: nowrap;
		transition:
			transform var(--speed) ease-out,
			border-bottom-width var(--speed) ease-out,
			background var(--speed);
	}
	.key.sm {
		height: 24px;
		padding: 0 7px;
		font-size: 10px;
	}
	.key:hover {
		border-color: var(--fg-dim);
		border-bottom-color: var(--key-edge);
		color: var(--fg);
	}
	/* Press: the cap travels down, the edge shortens, like a calculator key. */
	.key:active:not(:disabled) {
		transform: translateY(2px);
		border-bottom-width: 1px;
		margin-bottom: 2px;
	}
	.key.active {
		background: var(--surface-2);
		border-bottom-width: 1px;
		transform: translateY(2px);
		margin-bottom: 2px;
		box-shadow: inset 0 0 0 1px var(--line);
	}
	.key.primary {
		background: var(--orange);
		border-color: var(--orange);
		border-bottom-color: #9e3100;
		color: #111;
		font-weight: 700;
	}
	.key.primary:hover {
		color: #111;
		filter: brightness(1.08);
	}
	.key.danger {
		color: var(--pink);
	}
	.key.ghost {
		background: transparent;
		border-color: transparent;
		border-bottom-color: transparent;
	}
	.key.ghost:hover {
		border-color: var(--line);
	}
	.key:disabled {
		opacity: 0.45;
		cursor: not-allowed;
	}
	.led {
		width: 6px;
		height: 6px;
		background: var(--line-strong);
		flex: none;
	}
	.led.on {
		background: var(--orange);
		box-shadow: 0 0 6px var(--orange);
	}
	.kbd {
		font-size: 9px;
		color: var(--fg-dim);
		border: 1px solid var(--line);
		padding: 0 3px;
		line-height: 14px;
	}
	.primary .kbd {
		color: #111;
		border-color: rgba(0, 0, 0, 0.35);
	}
</style>
