<script lang="ts">
	import KeyButton from '#lib/components/KeyButton.svelte';
	import ProjectsTable from '#lib/components/ProjectsTable.svelte';
	import { ws } from '#lib/store.svelte.ts';

	let showDone = $state(false);

	function newProject() {
		const name = prompt('Project name');
		if (name?.trim()) ws.createProject(name.trim());
	}
</script>

<section class="enclosure">
	<header>
		Projects
		<span class="count num">{Object.values(ws.data.projects).filter((p) => showDone || p.status !== 'done').length}</span>
		<span class="spacer"></span>
		<KeyButton size="sm" led active={showDone} onclick={() => (showDone = !showDone)}>Done</KeyButton>
		<KeyButton size="sm" onclick={newProject}>+ Project</KeyButton>
	</header>
	<ProjectsTable {showDone} />
</section>
