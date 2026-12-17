<script lang="ts">
	import { ws } from '#lib/store.svelte.ts';
	import Modal from './Modal.svelte';
	import KeyButton from './KeyButton.svelte';

	let open = $state(false);
	const mode = $derived(
		ws.conflicts.length ? 'conflict' : !ws.online ? 'offline' : ws.syncing || ws.outbox.length ? 'syncing' : 'online'
	);
	const label = $derived(
		{
			conflict: `${ws.conflicts.length} CONFLICT`,
			offline: ws.outbox.length ? `OFFLINE · ${ws.outbox.length} QUEUED` : 'OFFLINE',
			syncing: 'SYNC',
			online: 'LINK'
		}[mode]
	);
</script>

<button class="sync {mode}" onclick={() => (open = true)} title="Sync status">
	<span class="lamp"></span>
	<span>{label}</span>
	<span class="rev num">r{ws.rev}</span>
</button>

{#if open}
	<Modal title="Sync" onclose={() => (open = false)}>
		<div class="stack">
			<div class="row"><span class="label">State</span><span class="spacer"></span><span>{mode}</span></div>
			<div class="row"><span class="label">Revision</span><span class="spacer"></span><span class="num">{ws.rev}</span></div>
			<div class="row"><span class="label">Queued changes</span><span class="spacer"></span><span class="num">{ws.outbox.length}</span></div>
			{#if ws.outbox.length}
				<ul class="list enclosure">
					{#each ws.outbox as op (op.key)}
						<li><span class="dim">{op.method}</span><span>{op.label}</span><span></span></li>
					{/each}
				</ul>
			{/if}
			{#if ws.conflicts.length}
				<p class="label">Conflicts: kept the server copy. Re-apply your change on top, or drop it.</p>
				<ul class="list enclosure">
					{#each ws.conflicts as c, i (i)}
						<li>
							<span class="warn">!</span>
							<span>{c.op.label} <span class="dim">({c.message})</span></span>
							<span class="row">
								{#if c.current}<KeyButton size="sm" onclick={() => ws.reapply(c)}>Re-apply mine</KeyButton>{/if}
								<KeyButton size="sm" onclick={() => ws.dismissConflict(c)}>Drop</KeyButton>
							</span>
						</li>
					{/each}
				</ul>
			{/if}
			<div class="row">
				<KeyButton onclick={() => ws.goOnline()}>Sync now</KeyButton>
			</div>
		</div>
	</Modal>
{/if}

<style>
	.sync {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		background: none;
		border: var(--rule);
		height: 24px;
		padding: 0 8px;
		font-size: 10px;
		letter-spacing: 0.12em;
		cursor: pointer;
		color: var(--fg-dim);
	}
	.lamp {
		width: 7px;
		height: 7px;
		background: var(--green);
		box-shadow: 0 0 5px var(--green);
	}
	.syncing .lamp {
		background: var(--yellow);
		box-shadow: 0 0 5px var(--yellow);
		animation: blink 0.6s steps(2) infinite;
	}
	.offline .lamp {
		background: var(--slate);
		box-shadow: none;
	}
	.conflict .lamp {
		background: var(--orange);
		box-shadow: 0 0 6px var(--orange);
	}
	.conflict {
		color: var(--orange);
		border-color: var(--orange);
	}
	.rev {
		color: var(--line-strong);
	}
	.warn {
		color: var(--orange);
	}
	@keyframes blink {
		50% {
			opacity: 0.3;
		}
	}
</style>
