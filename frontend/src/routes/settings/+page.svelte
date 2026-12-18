<script lang="ts">
	import DeletedItems from '#lib/components/DeletedItems.svelte';
	import KeyButton from '#lib/components/KeyButton.svelte';
	import { page } from '$app/state';
	import { ws } from '#lib/store.svelte.ts';
	import { onMount } from 'svelte';

	let inbox = $state<any>(null);
	let sys = $state<{ version: string; updater_configured: boolean } | null>(null);
	let updating = $state(false);

	async function refresh() {
		[inbox, sys] = await Promise.all([ws.inboxStatus().catch(() => null), ws.systemInfo().catch(() => null)]);
	}
	onMount(() => {
		refresh();
		const g = page.url.searchParams.get('gmail');
		if (g === 'connected') ws.notify('Gmail connected (read-only)');
		if (g === 'error') ws.notify(`Gmail: ${page.url.searchParams.get('msg') ?? 'sign-in failed'}`, 'err');
	});

	async function disconnect() {
		if (!confirm('Disconnect Gmail? The app will lose read access until you connect again.')) return;
		await ws.gmailDisconnect();
		ws.notify('Gmail disconnected');
		refresh();
	}

	async function update() {
		if (!confirm('Pull the latest version and restart the app? It will be unavailable for a few seconds.')) return;
		updating = true;
		try {
			await ws.systemUpdate();
			ws.notify('Update started. The page reloads when the app is back.');
			const before = sys?.version;
			// Poll until the server answers with a different version (or give up after 3 minutes).
			for (let i = 0; i < 60; i++) {
				await new Promise((r) => setTimeout(r, 3000));
				const now = await ws.systemInfo().catch(() => null);
				if (now && now.version !== before) return location.reload();
			}
			ws.notify('No new version arrived. It may already be up to date.', 'warn');
		} catch (e: any) {
			ws.notify(e?.message ?? 'Update failed', 'err');
		} finally {
			updating = false;
		}
	}

	const origin = typeof location !== 'undefined' ? location.origin : 'http://your-server:8080';
	const cmd = `claude mcp add --transport http workspace-app ${origin}/mcp --header "Authorization: Bearer <WORKSPACE_TOKEN>"`;

	function copy() {
		navigator.clipboard?.writeText(cmd).then(() => ws.notify('Copied'));
	}
</script>

<div class="settings">
	<section class="enclosure">
		<header>Claude Code (MCP)</header>
		<div class="pad stack">
			<p>Run this once in a terminal to connect Claude Code to this workspace:</p>
			<pre class="cmd">{cmd}</pre>
			<div class="row"><KeyButton size="sm" onclick={copy}>Copy</KeyButton></div>
			<p class="dim">
				Direct board writes from Claude are <strong>{ws.directWrites ? 'ON' : 'OFF'}</strong>.
				{ws.directWrites
					? 'add_task writes straight to a board when you ask Claude to.'
					: 'Everything Claude adds waits in Triage for your approval. Set MCP_DIRECT_WRITES=true on the server to change this.'}
			</p>
			<p class="dim">Tools: list_projects, get_project_context, get_project_board, get_today, list_jobs, search, propose_task, add_task, add_idea, update_task_status. There are no delete tools.</p>
		</div>
	</section>

	<section class="enclosure">
		<header>Email</header>
		<div class="pad stack">
			{#if inbox?.gmail_connected}
				<div class="row">
					<span class="ok">●</span><span>Gmail connected: <strong>{inbox.gmail_email}</strong> (read-only)</span>
					<span class="spacer"></span>
					<KeyButton size="sm" variant="ghost" onclick={disconnect}>Disconnect</KeyButton>
				</div>
			{:else if inbox?.gmail_available}
				<div class="row">
					<span class="dim">Gmail isn't connected.</span>
					<span class="spacer"></span>
					<KeyButton size="sm" variant="primary" onclick={() => (location.href = '/api/gmail/connect')}>Connect Gmail</KeyButton>
				</div>
			{:else if inbox?.provider === 'imap'}
				<p>Using the IMAP fallback (app password). Set up Gmail OAuth to replace it; see the README.</p>
			{:else}
				<p class="dim">Not set up. Create a Google OAuth client and set GMAIL_CLIENT_ID and GMAIL_CLIENT_SECRET on the server (README, "Email").</p>
			{/if}
			<p class="dim">
				The app asks Google for read-only access (<code>gmail.readonly</code>) and nothing more, so it can't send, delete, label or mark
				mail as read. Scans run only when you press Refresh. You can revoke access here or in your Google account.
			</p>
		</div>
	</section>

	<section class="enclosure">
		<header>Version &amp; updates</header>
		<div class="pad stack">
			<div class="row">
				<span class="label">Running</span><span class="num">{sys?.version ?? '…'}</span>
				<span class="spacer"></span>
				<KeyButton size="sm" variant="primary" onclick={update} disabled={updating || !sys?.updater_configured}>
					{updating ? 'Updating…' : 'Update now'}
				</KeyButton>
			</div>
			<p class="dim">
				{sys?.updater_configured
					? 'Pulls the latest image built from GitHub and restarts the container. Nothing updates unless you press this.'
					: 'Remote updates aren\'t set up. Set UPDATER_URL and UPDATER_TOKEN and run the updater container (README, "Updates").'}
			</p>
		</div>
	</section>

	<DeletedItems />

	<section class="enclosure">
		<header>This device</header>
		<div class="pad stack">
			<div class="row"><span class="label">Revision</span><span class="spacer"></span><span class="num">{ws.rev}</span></div>
			<div class="row"><span class="label">Queued changes</span><span class="spacer"></span><span class="num">{ws.outbox.length}</span></div>
			<p class="dim">Install from your browser's menu ("Install app" / "Add to Home screen") to use it like a native app. It keeps working offline and syncs when the connection returns.</p>
			<div class="row"><KeyButton variant="danger" onclick={() => ws.logout()}>Log out &amp; clear local cache</KeyButton></div>
		</div>
	</section>

	<section class="enclosure">
		<header>Keys</header>
		<table class="keys">
			<tbody>
				<tr><td class="num">N</td><td>Quick capture</td></tr>
				<tr><td class="num">T</td><td>Today</td></tr>
				<tr><td class="num">/</td><td>Focus search (where there is one)</td></tr>
				<tr><td class="num">G H / G T / G I / G P / G E</td><td>Home / To-do / Ideas / Projects / Email</td></tr>
				<tr><td class="num">G J</td><td>Job pipeline</td></tr>
				<tr><td class="num">G C / G S</td><td>Recurring rules / Settings</td></tr>
				<tr><td class="num">Ctrl+Enter</td><td>Save in editors</td></tr>
			</tbody>
		</table>
	</section>
</div>

<style>
	.settings {
		max-width: 860px;
		margin: 0 auto;
		display: flex;
		flex-direction: column;
		gap: 12px;
	}
	.pad {
		padding: 12px 14px;
	}
	.pad p {
		margin: 0;
	}
	.cmd {
		background: var(--monokai);
		color: var(--yellow);
		border: var(--rule);
		padding: 10px;
		white-space: pre-wrap;
		word-break: break-all;
		margin: 0;
	}
	.ok {
		color: var(--green);
	}
	.keys {
		width: 100%;
		border-collapse: collapse;
	}
	.keys td {
		padding: 5px 14px;
		border-bottom: var(--rule);
	}
	.keys td:first-child {
		color: var(--orange);
		width: 260px;
	}
</style>
