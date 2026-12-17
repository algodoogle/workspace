import adapter from '@sveltejs/adapter-static';
import { withPwa } from '@vite-pwa/sveltekit';
import { defineConfig } from 'vitest/config';

const backend = (globalThis as any).process?.env?.BACKEND_URL ?? 'http://127.0.0.1:8000';

export default defineConfig({
	plugins: [
		withPwa(
			// SvelteKit options. Single-page app: FastAPI serves 200.html for every non-file route.
			{ adapter: adapter({ fallback: '200.html' }) },
			// PWA options
			{
				registerType: 'autoUpdate',
				kit: { adapterFallback: '200.html', spa: true },
				manifest: {
					name: 'Workspace',
					short_name: 'Workspace',
					description: 'Life, projects, ideas and job search: one quiet command center.',
					theme_color: '#111111',
					background_color: '#111111',
					display: 'standalone',
					start_url: '/',
					icons: [
						{ src: '/icon-192.png', sizes: '192x192', type: 'image/png' },
						{ src: '/icon-512.png', sizes: '512x512', type: 'image/png' },
						{ src: '/icon-512.png', sizes: '512x512', type: 'image/png', purpose: 'maskable' }
					]
				},
				generateSW: {
					globPatterns: ['**/*.{js,css,html,svg,png,woff2,webmanifest}'],
					// SPA: nothing is prerendered, so the plugin's prerendered/** pattern matches no files.
					globStrict: false,
					navigateFallback: '/200.html',
					navigateFallbackDenylist: [/^\/api\//, /^\/mcp/, /^\/healthz/]
				}
			}
		)
	],
	server: {
		proxy: {
			'/api': { target: backend, changeOrigin: true },
			'/mcp': { target: backend, changeOrigin: true }
		}
	},
	test: { include: ['src/**/*.test.ts'] }
});
