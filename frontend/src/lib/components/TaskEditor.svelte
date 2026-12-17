<script lang="ts">
	import { untrack } from 'svelte';
	import { ws } from '#lib/store.svelte.ts';
	import type { ChecklistItem, Priority, Task, TaskStatus } from '#lib/types.ts';
	import KeyButton from './KeyButton.svelte';
	import MarkdownView from './MarkdownView.svelte';
	import Modal from './Modal.svelte';
	import TagInput from './TagInput.svelte';

	interface Props {
		task?: Task | null;
		/** defaults for a new task */
		defaults?: Partial<Task>;
		onclose: () => void;
	}
	let { task = null, defaults = {}, onclose }: Props = $props();

	// Snapshot the initial values: edits stay local until Save.
	const base = untrack(() => task ?? ({ ...defaults } as Partial<Task>));
	let title = $state(base.title ?? '');
	let description = $state(base.description_md ?? '');
	let priority = $state<Priority>(base.priority ?? 'normal');
	let status = $state<TaskStatus>(base.status ?? 'todo');
	let tags = $state((base.tags ?? []).join(' '));
	let due = $state(base.due_at ? base.due_at.slice(0, 16) : '');
	let url = $state(base.url ?? '');
	let domain = $state(base.domain ?? 'life');
	let projectId = $state<number | null>(base.project_id ?? null);
	let preview = $state(false);
	let checklist = $state<ChecklistItem[]>((base.checklist ?? []).map((c) => ({ ...c })));
	let newItem = $state('');

	function addItem(e?: Event) {
		e?.preventDefault();
		const text = newItem.trim();
		if (!text) return;
		checklist.push({ text, done: false });
		newItem = '';
	}

	const projects = $derived(Object.values(ws.data.projects).filter((p) => p.status !== 'done'));

	function save() {
		if (!title.trim()) return;
		const body: Partial<Task> = {
			title: title.trim(),
			description_md: description,
			priority,
			tags: tags.split(/[\s,]+/).map((t) => t.replace(/^#/, '').toLowerCase()).filter(Boolean),
			due_at: due ? `${due}:00`.slice(0, 19) : null,
			url: url.trim(),
			domain: projectId ? 'project' : domain,
			project_id: projectId
		};
		addItem();
		const items = checklist.filter((c) => c.text.trim()).map((c) => ({ text: c.text.trim(), done: c.done }));
		if (task) {
			if (projectId !== task.project_id) body.column_id = null;
			ws.update('tasks', task.id, body, `edit "${body.title}"`);
			if (status !== task.status) ws.setTaskStatus(ws.data.tasks[task.id] ?? task, status);
			if (JSON.stringify(items) !== JSON.stringify(task.checklist ?? [])) ws.setChecklist(ws.data.tasks[task.id] ?? task, items);
		} else {
			ws.addTask({ ...defaults, ...body, status, checklist: items }, `add "${body.title}"`);
		}
		onclose();
	}

	function del() {
		if (task && confirm(`Delete "${task.title}"?`)) {
			ws.remove('tasks', task.id, `delete "${task.title}"`);
			onclose();
		}
	}

	function onkey(e: KeyboardEvent) {
		if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) save();
	}
</script>

<Modal title={task ? `Task #${task.id > 0 ? task.id : 'new'}` : 'New task'} {onclose} wide>
	<!-- svelte-ignore a11y_no_static_element_interactions -->
	<div class="grid" onkeydown={onkey}>
		<label class="full">
			<span class="label">Title</span>
			<!-- svelte-ignore a11y_autofocus -->
			<input type="text" bind:value={title} autofocus placeholder="Do the laundry" />
		</label>

		<label>
			<span class="label">Project</span>
			<select bind:value={projectId}>
				<option value={null}>(none: standalone)</option>
				{#each projects as p (p.id)}<option value={p.id}>{p.name}</option>{/each}
			</select>
		</label>
		{#if !projectId}
			<label>
				<span class="label">Domain</span>
				<select bind:value={domain}>
					<option value="life">Life / errand</option>
					<option value="job">Job search</option>
				</select>
			</label>
		{/if}
		<label>
			<span class="label">Status</span>
			<select bind:value={status}>
				<option value="todo">TODO</option>
				<option value="in_progress">In progress</option>
				<option value="on_hold">On hold</option>
				<option value="done">Done</option>
			</select>
		</label>
		<label>
			<span class="label">Priority</span>
			<select bind:value={priority}>
				<option value="low">Low</option>
				<option value="normal">Normal</option>
				<option value="high">High</option>
				<option value="urgent">Urgent</option>
			</select>
		</label>
		<label>
			<span class="label">Due / appointment</span>
			<input type="datetime-local" bind:value={due} />
		</label>
		<div class="field">
			<label for="task-tags" class="label">Tags</label>
			<TagInput id="task-tags" bind:value={tags} placeholder="errand python godot" />
		</div>
		<label class="full">
			<span class="label">Link</span>
			<input type="url" bind:value={url} placeholder="https://" />
		</label>

		<div class="full">
			<span class="label">Subtasks{#if checklist.length} · {checklist.filter((c) => c.done).length}/{checklist.length}{/if}</span>
			<ul class="checklist">
				{#each checklist as item, i (i)}
					<li>
						<input type="checkbox" bind:checked={item.done} aria-label="Done" />
						<input type="text" class="item" class:ticked={item.done} bind:value={item.text} aria-label="Subtask" />
						<button class="rm" title="Remove subtask" onclick={() => checklist.splice(i, 1)}>×</button>
					</li>
				{/each}
				<li>
					<span class="plus">+</span>
					<input
						type="text"
						class="item"
						placeholder="add a subtask, Enter to add"
						bind:value={newItem}
						onkeydown={(e) => e.key === 'Enter' && !e.ctrlKey && !e.metaKey && addItem(e)}
					/>
				</li>
			</ul>
			<p class="hint dim">When every subtask is ticked, the card moves to Done.</p>
		</div>

		<div class="full">
			<div class="row">
				<span class="label">Description: markdown, ```python code blocks```</span>
				<span class="spacer"></span>
				<KeyButton size="sm" led active={preview} onclick={() => (preview = !preview)}>Preview</KeyButton>
			</div>
			{#if preview}
				<div class="preview"><MarkdownView source={description || '_Nothing yet._'} /></div>
			{:else}
				<textarea bind:value={description} rows="10" spellcheck="false"></textarea>
			{/if}
		</div>
		{#if task && task.origin !== 'user'}
			<p class="full dim">Origin: {task.origin === 'claude' ? 'Claude Code' : 'Inbox'}</p>
		{/if}
	</div>

	{#snippet footer()}
		{#if task}<KeyButton variant="danger" onclick={del}>Delete</KeyButton>{/if}
		<span class="spacer"></span>
		<KeyButton onclick={onclose}>Cancel</KeyButton>
		<KeyButton variant="primary" kbd="Ctrl+↵" onclick={save}>Save</KeyButton>
	{/snippet}
</Modal>

<style>
	.grid {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
		gap: 10px 12px;
	}
	label {
		display: flex;
		flex-direction: column;
		gap: 4px;
	}
	.full {
		grid-column: 1 / -1;
	}
	.field {
		display: flex;
		flex-direction: column;
		gap: 4px;
	}
	.preview {
		border: var(--rule);
		padding: 8px 12px;
		min-height: 120px;
		margin-top: 4px;
		background: var(--surface-2);
	}
	textarea {
		margin-top: 4px;
	}
	.checklist {
		list-style: none;
		margin: 4px 0 0;
		padding: 0;
		display: flex;
		flex-direction: column;
		gap: 4px;
	}
	.checklist li {
		display: flex;
		align-items: center;
		gap: 8px;
	}
	.checklist input[type='checkbox'] {
		width: auto;
		margin: 0;
		accent-color: var(--orange);
	}
	.item {
		flex: 1;
		padding: 2px 6px;
	}
	.item.ticked {
		color: var(--fg-dim);
		text-decoration: line-through;
	}
	.plus {
		width: 13px;
		text-align: center;
		color: var(--fg-dim);
	}
	.rm {
		background: none;
		border: 0;
		color: var(--fg-dim);
		cursor: pointer;
		font-size: var(--fs-md, 14px);
	}
	.rm:hover {
		color: var(--pink);
	}
	.hint {
		margin: 4px 0 0;
		font-size: var(--fs-xs);
	}
</style>
