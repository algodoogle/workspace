<script lang="ts">
	import KeyButton from '#lib/components/KeyButton.svelte';
	import { ws } from '#lib/store.svelte.ts';

	const origin = typeof location !== 'undefined' ? location.origin : 'http://your-server:8080';
	const cmd = `claude mcp add --transport http workspace ${origin}/mcp --header "Authorization: Bearer <WORKSPACE_TOKEN>"`;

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
		<div class="pad">
			<p class="dim">
				{ws.imapConfigured ? 'Read-only IMAP is configured.' : 'Not configured.'} Set IMAP_USER and IMAP_PASSWORD (a Gmail app password)
				in the server's environment. The app opens the mailbox read-only and only peeks at messages, so nothing is marked as read.
			</p>
		</div>
	</section>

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
				<tr><td class="num">G P / G T / G I / G J / G R</td><td>Portfolio / Today / Ideas / Jobs / Triage</td></tr>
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
