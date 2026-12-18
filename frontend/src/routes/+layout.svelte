<script lang="ts">
	import '#lib/styles/app.css';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import KeyButton from '#lib/components/KeyButton.svelte';
	import QuickCapture from '#lib/components/QuickCapture.svelte';
	import ScaleControl from '#lib/components/ScaleControl.svelte';
	import TagWindow from '#lib/components/TagWindow.svelte';
	import SyncIndicator from '#lib/components/SyncIndicator.svelte';
	import { ws } from '#lib/store.svelte.ts';
	import { pendingTriage, todayView } from '#lib/views.ts';
	import { localDate } from '#lib/store.svelte.ts';
	import { onMount, type Snippet } from 'svelte';

	let { children }: { children: Snippet } = $props();
	let capture = $state(false);
	let token = $state('');
	let loginError = $state('');
	let gPressed = false;

	onMount(() => {
		ws.start();
		// Offline shell: the service worker is generated at build time (not in dev).
		if (!import.meta.env.DEV && 'serviceWorker' in navigator) {
			navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch((e) => console.warn('SW registration failed', e));
		}
	});

	const triageCount = $derived(pendingTriage(Object.values(ws.data.triage)).length);
	const todayCount = $derived.by(() => {
		const v = todayView(Object.values(ws.data.tasks), Object.values(ws.data.recurring), Object.values(ws.data.jobs), localDate(), '');
		return v.tasks.length + v.recurring.length + v.jobs.length;
	});

	const nav = [
		{ href: '/today', label: 'To-do', key: 'T' },
		{ href: '/ideas', label: 'Ideas', key: 'I' },
		{ href: '/projects', label: 'Projects', key: 'P' },
		{ href: '/jobs', label: 'Jobs', key: 'J' },
		{ href: '/triage', label: 'Email', key: 'E' }
	];
	const active = (href: string) => (href === '/' ? page.url.pathname === '/' : page.url.pathname.startsWith(href));

	function typing(e: KeyboardEvent) {
		const el = e.target as HTMLElement;
		return el.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName);
	}

	function onkey(e: KeyboardEvent) {
		if (typing(e) || e.ctrlKey || e.metaKey || e.altKey || document.querySelector('[role="dialog"]')) return;
		const k = e.key.toLowerCase();
		if (gPressed) {
			gPressed = false;
			const map: Record<string, string> = { h: '/', p: '/projects', t: '/today', i: '/ideas', j: '/jobs', e: '/triage', r: '/triage', s: '/settings', c: '/recurring' };
			if (map[k]) {
				e.preventDefault();
				goto(map[k]);
			}
			return;
		}
		if (k === 'g') gPressed = true;
		else if (k === 'n') {
			e.preventDefault();
			capture = true;
		} else if (k === 't') goto('/today');
		else if (k === '/') {
			const s = document.querySelector<HTMLInputElement>('input[type="search"]');
			if (s) {
				e.preventDefault();
				s.focus();
			}
		}
	}

	async function login(e: SubmitEvent) {
		e.preventDefault();
		loginError = '';
		try {
			await ws.login(token.trim());
			token = '';
		} catch {
			loginError = 'Token rejected';
		}
	}

	function toggleTheme() {
		const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
		document.documentElement.dataset.theme = next;
		localStorage.setItem('ws-theme', next);
	}
</script>

<svelte:window onkeydown={onkey} />

{#if ws.authed === 'no'}
	<main class="login">
		<form class="enclosure" onsubmit={login}>
			<header><span class="brand-dot"></span> WORKSPACE · UNIT 01</header>
			<div class="stack pad">
				<label class="stack">
					<span class="label">Access token</span>
					<!-- svelte-ignore a11y_autofocus -->
					<input type="password" bind:value={token} autofocus autocomplete="current-password" />
				</label>
				{#if loginError}<p class="err">{loginError}</p>{/if}
				<KeyButton type="submit" variant="primary">Unlock</KeyButton>
				<p class="dim small">The WORKSPACE_TOKEN set on the server.</p>
			</div>
		</form>
	</main>
{:else}
	<div class="shell">
		<header class="top">
			<a class="brand" href="/" title="Home (g then h)">
				<span class="brand-dot"></span>
				<span class="brand-name">WORKSPACE</span>
				<span class="brand-unit">U-01</span>
			</a>
			<nav>
				{#each nav as item (item.href)}
					<KeyButton href={item.href} size="sm" active={active(item.href)} led title="g then {item.key.toLowerCase()}">
						{item.label}
						{#if item.href === '/today' && todayCount}<span class="badge num">{todayCount}</span>{/if}
						{#if item.href === '/triage' && triageCount}<span class="badge hot num">{triageCount}</span>{/if}
					</KeyButton>
				{/each}
			</nav>
			<span class="spacer"></span>
			<input
				class="search"
				type="search"
				placeholder="/ search"
				value={page.url.pathname === '/search' ? (page.url.searchParams.get('q') ?? '') : ''}
				oninput={(e) => goto(`/search?q=${encodeURIComponent(e.currentTarget.value)}`, { reset: false, replaceState: page.url.pathname === '/search' })}
			/>
			<KeyButton size="sm" variant="primary" kbd="N" onclick={() => (capture = true)}>+ Capture</KeyButton>
			<ScaleControl />
			<SyncIndicator />
			<KeyButton size="sm" variant="ghost" onclick={toggleTheme} title="Toggle light/dark">◐</KeyButton>
			<KeyButton size="sm" variant="ghost" href="/settings" title="Settings">⚙</KeyButton>
		</header>

		<main class="content">
			{#if !ws.ready}
				<p class="dim">Loading…</p>
			{:else}
				{@render children()}
			{/if}
		</main>
	</div>
{/if}

{#if capture}<QuickCapture onclose={() => (capture = false)} />{/if}

{#if ws.openTag}
	{#key ws.openTag}<TagWindow tag={ws.openTag} onclose={() => (ws.openTag = null)} />{/key}
{/if}

{#if ws.toast}
	<div class="toast {ws.toast.tone}" role="status">
		{ws.toast.text}
		{#if ws.toast.action}<button onclick={ws.toast.action.run}>{ws.toast.action.label}</button>{/if}
	</div>
{/if}

<style>
	.shell {
		min-height: calc(100vh / var(--ui-scale, 1));
		display: flex;
		flex-direction: column;
	}
	.top {
		position: sticky;
		top: 0;
		z-index: 20;
		display: flex;
		align-items: center;
		gap: 10px;
		padding: 8px 16px;
		background: var(--bg);
		border-bottom: var(--rule);
		flex-wrap: wrap;
	}
	nav {
		display: flex;
		gap: 6px;
		flex-wrap: wrap;
	}
	.brand {
		display: flex;
		align-items: center;
		gap: 8px;
		margin-right: 8px;
	}
	.brand-dot {
		display: inline-block;
		width: 10px;
		height: 10px;
		background: var(--orange);
	}
	.brand-name {
		font-weight: 700;
		letter-spacing: 0.2em;
		font-size: var(--fs-sm);
	}
	.brand-unit {
		font-size: 10px;
		color: var(--fg-dim);
		border: var(--rule);
		padding: 0 4px;
	}
	.search {
		width: 170px;
		height: 24px;
		padding: 2px 8px;
		font-size: var(--fs-sm);
	}
	.badge {
		margin-left: 2px;
		color: var(--fg-dim);
	}
	.badge.hot {
		color: var(--orange);
	}
	.content {
		flex: 1;
		padding: 16px;
		max-width: 1500px;
		width: 100%;
		margin: 0 auto;
	}
	.login {
		min-height: calc(100vh / var(--ui-scale, 1));
		display: grid;
		place-items: center;
		padding: 16px;
	}
	.login form {
		width: min(360px, 100%);
	}
	.pad {
		padding: 16px;
	}
	.err {
		color: var(--pink);
		margin: 0;
	}
	.small {
		font-size: var(--fs-xs);
		margin: 0;
	}
	.toast {
		position: fixed;
		bottom: 16px;
		left: 50%;
		transform: translateX(-50%);
		background: var(--surface);
		border: 1px solid var(--line-strong);
		border-left: 3px solid var(--green);
		padding: 8px 14px;
		z-index: 60;
		font-size: var(--fs-sm);
	}
	.toast button {
		margin-left: 10px;
		padding: 0 6px;
		background: none;
		border: 1px solid var(--orange);
		color: var(--orange);
		text-transform: uppercase;
		letter-spacing: 0.08em;
		font-size: var(--fs-xs);
		cursor: pointer;
	}
	.toast.warn {
		border-left-color: var(--yellow);
	}
	.toast.err {
		border-left-color: var(--orange);
	}
	:global([data-phone]) .top {
		padding: 8px;
	}
	:global([data-phone]) .content {
		padding: 10px;
	}
	:global([data-phone]) .brand-unit {
		display: none;
	}
	:global([data-phone]) nav {
		order: 10;
		width: 100%;
		display: grid;
		grid-template-columns: repeat(5, 1fr);
	}
</style>
