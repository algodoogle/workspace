<script lang="ts">
	import { ws } from '#lib/store.svelte.ts';
	import { parseTags } from '#lib/views.ts';
	import KeyButton from './KeyButton.svelte';
	import Modal from './Modal.svelte';

	let { onclose, projectId = null }: { onclose: () => void; projectId?: number | null } = $props();
	let kind = $state<'life' | 'idea' | 'job'>('life');
	let text = $state('');

	function save() {
		const raw = text.trim();
		if (!raw) return;
		const { text: clean, tags } = parseTags(raw);
		if (kind === 'idea') ws.create('ideas', { body_md: raw, tags, project_id: projectId }, 'capture idea');
		else ws.addTask({ title: clean || raw, tags, domain: kind }, `add "${clean}"`);
		ws.notify(kind === 'idea' ? 'Idea captured' : 'Added to Today');
		onclose();
	}
</script>

<Modal title="Quick capture" {onclose}>
	<form class="stack" onsubmit={(e) => (e.preventDefault(), save())}>
		<div class="row">
			<KeyButton size="sm" led active={kind === 'life'} onclick={() => (kind = 'life')}>Life task</KeyButton>
			<KeyButton size="sm" led active={kind === 'idea'} onclick={() => (kind = 'idea')}>Idea</KeyButton>
			<KeyButton size="sm" led active={kind === 'job'} onclick={() => (kind = 'job')}>Job task</KeyButton>
		</div>
		<!-- svelte-ignore a11y_autofocus -->
		<input
			type="text"
			bind:value={text}
			autofocus
			placeholder={kind === 'idea' ? 'Idea: mod that adds… #factorio' : 'Go to the shops #errand'}
		/>
		<p class="dim">Enter to save. #tags are picked out. Esc to close.</p>
	</form>
</Modal>
