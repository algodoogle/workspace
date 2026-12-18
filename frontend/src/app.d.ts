// See https://svelte.dev/docs/kit/types#app.d.ts
declare global {
	namespace App {}
	interface Window {
		/** Display scale, defined in app.html so it applies before first paint. */
		uiScale: {
			value: number;
			saved(): number | null;
			auto(): number;
			save(n: number | null): void;
			apply(): void;
		};
	}
}

export {};
