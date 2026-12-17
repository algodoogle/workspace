<script lang="ts">
	import { page } from '$app/state';
	import TaskEditor from '#lib/components/TaskEditor.svelte';
	import TaskRow from '#lib/components/TaskRow.svelte';
	import { ws } from '#lib/store.svelte.ts';
	import type { Task } from '#lib/types.ts';

	let editing = $state<Task | null>(null);
	const q = $derived((page.url.searchParams.get('q') ?? '').trim().toLowerCase());
	const has = (...fields: (string | null | undefined)[]) => fields.some((f) => f?.toLowerCase().includes(q));
	const tagHit = (tags: string[]) => q.startsWith('#') && tags.includes(q.slice(1));

	const projects = $derived(q ? Object.values(ws.data.projects).filter((p) => has(p.name, p.description_md, p.next_action) || tagHit(p.tags)) : []);
	const tasks = $derived(q ? Object.values(ws.data.tasks).filter((t) => has(t.title, t.description_md) || tagHit(t.tags)).slice(0, 100) : []);
	const jobs = $derived(q ? Object.values(ws.data.jobs).filter((j) => has(j.company, j.role, j.notes_md, j.next_action)) : []);
	const ideas = $derived(q ? Object.values(ws.data.ideas).filter((i) => has(i.body_md) || tagHit(i.tags)) : []);
</script>

<div class="results">
	{#if !q}
		<p class="dim">Type to search tasks, projects, jobs and ideas. Use #tag for an exact tag.</p>
	{:else}
		<div class="label">{projects.length + tasks.length + jobs.length + ideas.length} results for "{q}"</div>
		{#if projects.length}
			<section class="enclosure"><header>Projects</header>
				<ul class="list">{#each projects as p (p.id)}<li><span class="g">■</span><a href="/projects/{p.id}">{p.name}</a><span class="dim">{p.status}</span></li>{/each}</ul>
			</section>
		{/if}
		{#if tasks.length}
			<section class="enclosure"><header>Tasks</header>
				<ul class="list">{#each tasks as t (t.id)}<TaskRow task={t} onopen={(x) => (editing = x)} showProject />{/each}</ul>
			</section>
		{/if}
		{#if jobs.length}
			<section class="enclosure"><header>Jobs</header>
				<ul class="list">{#each jobs as j (j.id)}<li><span class="p">■</span><a href="/jobs">{j.company} <span class="dim">{j.role}</span></a><span class="dim">{j.stage}</span></li>{/each}</ul>
			</section>
		{/if}
		{#if ideas.length}
			<section class="enclosure"><header>Ideas</header>
				<ul class="list">
					{#each ideas as i (i.id)}
						<li><span class="y">"</span><a href={i.project_id ? `/projects/${i.project_id}` : '/ideas'}>{i.body_md.split('\n')[0].slice(0, 140)}</a><span class="dim">{i.status}</span></li>
					{/each}
				</ul>
			</section>
		{/if}
	{/if}
</div>

{#if editing}<TaskEditor task={editing} onclose={() => (editing = null)} />{/if}

<style>
	.results { max-width: 900px; margin: 0 auto; display: flex; flex-direction: column; gap: 12px; }
	.g { color: var(--c-project); }
	.p { color: var(--c-job); }
	.y { color: var(--c-idea); }
</style>
