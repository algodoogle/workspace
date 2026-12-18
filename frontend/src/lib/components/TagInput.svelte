<script lang="ts">
	import { ws } from '#lib/store.svelte.ts';
	import { knownTags, tagSuggestions } from '#lib/views.ts';
	import TagChip from './TagChip.svelte';

	/** A space-separated tag field with a dropdown of the tags already used across the workspace. */
	let { value = $bindable(''), id, placeholder = '' }: { value?: string; id?: string; placeholder?: string } = $props();

	let open = $state(false);
	let active = $state(-1);
	let input: HTMLInputElement;

	const known = $derived(
		knownTags(
			Object.values(ws.data.tasks),
			Object.values(ws.data.recurring),
			Object.values(ws.data.projects),
			Object.values(ws.data.ideas),
			Object.values(ws.data.jobs)
		)
	);
	const choices = $derived(tagSuggestions(value, known).slice(0, 30));
	const shown = $derived(open && choices.length > 0);

	function pick(tag: string) {
		// Replace the half-typed word (if any) with the chosen tag.
		const base = /[\s,]$/.test(value) || !value ? value : value.replace(/[^\s,]*$/, '');
		value = `${base}${tag} `;
		active = -1;
		input.focus();
	}

	function onkeydown(e: KeyboardEvent) {
		if (e.key === 'ArrowDown') {
			e.preventDefault();
			open = true;
			active = Math.min(active + 1, choices.length - 1);
		} else if (e.key === 'ArrowUp' && shown) {
			e.preventDefault();
			active = Math.max(active - 1, 0);
		} else if (e.key === 'Enter' && !e.ctrlKey && !e.metaKey && shown && active >= 0) {
			e.preventDefault();
			pick(choices[active]);
		} else if (e.key === 'Escape' && shown) {
			e.stopPropagation(); // close the list, not the dialog
			open = false;
		}
	}
</script>

<div class="taginput">
	<div class="field">
		<input
			{id}
			type="text"
			bind:this={input}
			bind:value
			{placeholder}
			autocomplete="off"
			role="combobox"
			aria-expanded={shown}
			aria-controls={id ? `${id}-list` : undefined}
			onfocus={() => (open = true)}
			onblur={() => (open = false)}
			oninput={() => {
				open = true;
				active = -1;
			}}
			{onkeydown}
		/>
		<button
			type="button"
			class="toggle"
			title="Show tags you've used before"
			aria-label="Show tags you've used before"
			tabindex="-1"
			onmousedown={(e) => {
				e.preventDefault();
				open = !open;
				input.focus();
			}}>▾</button
		>
	</div>
	{#if shown}
		<ul class="menu" role="listbox" id={id ? `${id}-list` : undefined}>
			{#each choices as tag, i (tag)}
				<li role="option" aria-selected={i === active}>
					<button type="button" class:active={i === active} onmousedown={(e) => (e.preventDefault(), pick(tag))}>
						<TagChip {tag} plain />
					</button>
				</li>
			{/each}
		</ul>
	{:else if open && !known.length}
		<p class="menu none">No tags used yet. Type one, e.g. errand.</p>
	{/if}
</div>

<style>
	.taginput {
		position: relative;
	}
	.field {
		display: flex;
	}
	.field input {
		flex: 1;
		min-width: 0;
	}
	.toggle {
		background: var(--surface-2);
		border: var(--rule);
		border-left: 0;
		color: var(--fg-dim);
		padding: 0 8px;
		cursor: pointer;
	}
	.toggle:hover {
		color: var(--orange);
	}
	.menu {
		position: absolute;
		top: 100%;
		left: 0;
		right: 0;
		z-index: 60;
		margin: 2px 0 0;
		padding: 2px 0;
		list-style: none;
		max-height: 200px;
		overflow-y: auto;
		background: var(--surface);
		border: 1px solid var(--line-strong);
	}
	.menu button {
		display: block;
		width: 100%;
		text-align: left;
		background: none;
		border: 0;
		padding: 3px 8px;
		cursor: pointer;
	}
	.menu button:hover,
	.menu button.active {
		background: var(--surface-2);
	}
	.none {
		padding: 6px 8px;
		font-size: var(--fs-xs);
		color: var(--fg-dim);
	}
</style>
