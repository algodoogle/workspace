<script lang="ts">
	import { page } from '$app/state';
	import TaskEditor from '#lib/components/TaskEditor.svelte';
	import TaskRow from '#lib/components/TaskRow.svelte';
	import { ws } from '#lib/store.svelte.ts';
	import type { SearchResults, Task } from '#lib/types.ts';

	let editing = $state<Task | null>(null);
	const q = $derived((page.url.searchParams.get('q') ?? '').trim());

	let found = $state<SearchResults | null>(null);
	let local = $state(false);
	let latest = 0;

	// Ask the server, again after each sync so edits show up. Offline, search this device's copy.
	$effect(() => {
		const query = q;
		void ws.rev;
		const run = ++latest;
		if (!query) {
			found = null;
			return;
		}
		const timer = setTimeout(async () => {
			let res: SearchResults;
			let offline = false;
			try {
				res = await ws.search(query);
			} catch {
				res = searchLocal(query.toLowerCase());
				offline = true;
			}
			if (run === latest) [found, local] = [res, offline];
		}, 150);
		return () => clearTimeout(timer);
	});

	function searchLocal(s: string): SearchResults {
		const tag = /^#\S+$/.test(s) ? s.slice(1) : '';
		const hit = (tags: string[], ...fields: (string | null | undefined)[]) =>
			tag ? tags.some((t) => t.toLowerCase() === tag) : fields.some((f) => f?.toLowerCase().includes(s));
		return {
			projects: Object.values(ws.data.projects).filter((p) => hit(p.tags, p.name, p.description_md, p.next_action)).slice(0, LIMIT),
			tasks: Object.values(ws.data.tasks).filter((t) => hit(t.tags, t.title, t.description_md)).slice(0, LIMIT),
			jobs: Object.values(ws.data.jobs).filter((j) => hit(j.tags, j.company, j.role, j.notes_md, j.next_action)).slice(0, LIMIT),
			ideas: Object.values(ws.data.ideas).filter((i) => hit(i.tags, i.body_md)).slice(0, LIMIT)
		};
	}

	const LIMIT = 50; // per kind, same as the server
	const projects = $derived(found?.projects ?? []);
	// Use the live row where there is one, so ticking a result updates it at once.
	const tasks = $derived((found?.tasks ?? []).map((t) => ws.data.tasks[t.id] ?? t));
	const jobs = $derived(found?.jobs ?? []);
	const ideas = $derived(found?.ideas ?? []);
	const capped = $derived([projects, tasks, jobs, ideas].some((l) => l.length >= LIMIT));
</script>

<div class="results">
	{#if !q}
		<p class="dim">Type to search tasks, projects, jobs and ideas. Use #tag for an exact tag.</p>
	{:else}
		<div class="label">
			{#if found}
				{projects.length + tasks.length + jobs.length + ideas.length} results for "{q}"{capped ? ` · first ${LIMIT} of each kind` : ''}{local ? ' · offline, from this device' : ''}
			{:else}
				Searching…
			{/if}
		</div>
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
