import DOMPurify from 'dompurify';
import hljs from 'highlight.js/lib/core';
import bash from 'highlight.js/lib/languages/bash';
import csharp from 'highlight.js/lib/languages/csharp';
import css from 'highlight.js/lib/languages/css';
import javascript from 'highlight.js/lib/languages/javascript';
import json from 'highlight.js/lib/languages/json';
import lua from 'highlight.js/lib/languages/lua';
import python from 'highlight.js/lib/languages/python';
import rust from 'highlight.js/lib/languages/rust';
import sql from 'highlight.js/lib/languages/sql';
import typescript from 'highlight.js/lib/languages/typescript';
import xml from 'highlight.js/lib/languages/xml';
import yaml from 'highlight.js/lib/languages/yaml';
import { Marked } from 'marked';
import { markedHighlight } from 'marked-highlight';

const langs = { bash, csharp, css, javascript, json, lua, python, rust, sql, typescript, xml, yaml };
for (const [name, lang] of Object.entries(langs)) hljs.registerLanguage(name, lang);
hljs.registerAliases(['py'], { languageName: 'python' });
hljs.registerAliases(['sh', 'shell', 'powershell', 'ps1'], { languageName: 'bash' });
hljs.registerAliases(['js'], { languageName: 'javascript' });
hljs.registerAliases(['ts'], { languageName: 'typescript' });
hljs.registerAliases(['html', 'svelte'], { languageName: 'xml' });
// GDScript reads close enough to Python for highlighting.
hljs.registerAliases(['gdscript', 'gd'], { languageName: 'python' });

const marked = new Marked(
	markedHighlight({
		emptyLangClass: 'hljs',
		langPrefix: 'hljs language-',
		highlight(code, lang) {
			const language = hljs.getLanguage(lang) ? lang : 'plaintext';
			return language === 'plaintext' ? escapeHtml(code) : hljs.highlight(code, { language }).value;
		}
	}),
	{ gfm: true, breaks: true }
);

function escapeHtml(s: string): string {
	return s.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]!);
}

const cache = new Map<string, string>();

export function renderMarkdown(src: string): string {
	if (!src) return '';
	const hit = cache.get(src);
	if (hit) return hit;
	const raw = marked.parse(src, { async: false }) as string;
	const clean = typeof window === 'undefined' ? '' : DOMPurify.sanitize(raw, { ADD_ATTR: ['target'] });
	if (cache.size > 500) cache.clear();
	cache.set(src, clean);
	return clean;
}
