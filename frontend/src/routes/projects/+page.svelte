<script lang="ts">
	import KeyButton from '#lib/components/KeyButton.svelte';
	import NewProject from '#lib/components/NewProject.svelte';
	import ProjectsTable from '#lib/components/ProjectsTable.svelte';
	import { ws } from '#lib/store.svelte.ts';

	let showDone = $state(false);

	let newProject = $state(false);
</script>

<section class="enclosure">
	<header>
		Projects
		<span class="count num">{Object.values(ws.data.projects).filter((p) => showDone || p.status !== 'done').length}</span>
		<span class="spacer"></span>
		<KeyButton size="sm" led active={showDone} onclick={() => (showDone = !showDone)}>Done</KeyButton>
		<KeyButton size="sm" onclick={() => (newProject = true)}>+ Project</KeyButton>
	</header>
	<ProjectsTable {showDone} />
</section>

{#if newProject}<NewProject onclose={() => (newProject = false)} />{/if}
