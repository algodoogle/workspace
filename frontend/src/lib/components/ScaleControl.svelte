<script lang="ts">
	/** Display scale: follows the screen (150% on 4K) until the slider is moved. Saved per device. */
	let saved = $state(window.uiScale.saved());
	let value = $state(Math.round(window.uiScale.value * 100));

	const sync = () => (value = Math.round(window.uiScale.value * 100));

	// Applied on release: rescaling mid-drag would move the slider out from under the pointer.
	function set(n: number | null) {
		window.uiScale.save(n);
		saved = n;
		sync();
	}
</script>

<svelte:window onresize={sync} />

<div class="scale" title="Display size">
	<input
		type="range"
		min="75"
		max="200"
		step="5"
		bind:value
		onchange={() => set(value / 100)}
		aria-label="Display size"
		aria-valuetext="{value}%"
	/>
	<button type="button" onclick={() => set(null)} disabled={saved === null} title={saved === null ? 'Set automatically for this screen' : 'Back to automatic'}>
		<span class="num">{value}%</span>{#if saved === null}<span class="auto">auto</span>{/if}
	</button>
</div>

<style>
	.scale {
		display: flex;
		align-items: center;
		gap: 6px;
	}
	input {
		width: 80px;
		margin: 0;
		accent-color: var(--orange);
		cursor: pointer;
	}
	button {
		display: flex;
		gap: 4px;
		min-width: 66px;
		background: none;
		border: 0;
		padding: 0;
		font-size: var(--fs-xs);
		color: var(--fg-dim);
		cursor: pointer;
	}
	button:disabled {
		cursor: default;
	}
	button:not(:disabled):hover {
		color: var(--orange);
	}
	:global([data-phone]) .scale {
		display: none;
	}
</style>
