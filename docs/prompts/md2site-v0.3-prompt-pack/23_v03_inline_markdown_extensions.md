# Prompt 23 — Inline Markdown extensions, custom ids, `[TOC]`, code-fence meta

**Goal:** close the everyday syntax gaps found in the probe: bare-URL autolinks, `==mark==`, `~sub~`, `^sup^`, emoji shortcodes, definition lists, `{#custom-id}`, `[TOC]`, and rich code-fence info strings (title, highlighted lines, line numbers).
**Depends on:** 19–22. **Read first:** `AGENTS.md`, `00_V03_CONTEXT.md`, `PRD_v0.3_delta.md` §3 (`linkify`, `inline_extras`, `emoji`, `toc_marker`, `toc_depth`), §4 (`MD2S013`), §5 (markup contracts: code blocks, inline TOC, headings), §6.
**Modules you own:** `markdown.py`, new `ext_inline.py` and `emoji_data.py`, `slug.py`, heading-id handling in `links.py` (fragment validation only), `static/css/md2site.css` (new elements), `static/js/app.js` (copy-button text extraction).
**Time box:** ~3 h.

## Manifest features to turn green
`bare_urls`, `inline_extras`, `emoji`, `deflist`, `custom_ids`, `toc_marker`, `code_meta` (see `tests/fixtures/mkdocs_syntax/expected.json`).

## Tasks
1. **Bare-URL autolinks** (`linkify`, default on) — a **core rule over `text` tokens** (not an inline rule: `text` swallows `h`/`w`/`@`), hand-written and linear-time, no regex with nested quantifiers.
   - Recognize `http://`, `https://`, `www.` (emit `https://` — record the deviation from GFM's `http://` in `docs/decisions.md`), and emails (→ `mailto:`).
   - GFM trailing rules: exclude trailing `?!.,:*_~'"`; exclude a trailing `)` only when unbalanced; do not swallow `&entity;`; stop at whitespace and `<`. A preceding character must be start/whitespace/`(`/`*`/`_`/`~`/`>`.
   - Never inside link text, images, code spans, existing autolinks (`<…>`), HTML, or fences. Output normal `link_open/link_close` tokens so the Prompt-04 external marking (`class="external"`, `rel="noopener"`) applies.
   - Cap candidate length (e.g. 2,000 chars) so a 5 MB URL-like token cannot stall; over-cap text stays literal.
2. **Inline extras** (`inline_extras`): `==mark==` → `<mark>`, `~sub~` → `<sub>`, `^sup^` → `<sup>`. Pandoc-style rules: no whitespace inside the delimiters, `\==`/`\~`/`\^` escape, `~~strike~~` unaffected, `2 ~ 3 ~ x` stays literal. First check which of these already exist in the installed `mdit-py-plugins`; reuse a plugin only if it passes the manifest **and** the linearity tests in `test_redos.py`; otherwise implement as delimiter-aware inline rules.
3. **Emoji** (`emoji`): `:name:` → character from a built-in table of ~150 common names (hand-written in `emoji_data.py`: faces, hands, symbols such as `warning`, `tada`, `rocket`, `white_check_mark`, `x`, `bulb`, `memo`, `books`, `construction`, `fire`, `eyes`, `thumbsup`/`+1`, `-1`, `heart`, `star`, `sparkles`, …). Unknown names stay literal; never inside code. The scan is a single pass using `str.find(":")` with a bounded name length (≤ 32) — no regex backtracking.
4. **Definition lists:** use `mdit_py_plugins.deflist.deflist_plugin`; add CSS (`dt` bold, `dd` indented). Contract: `<dl><dt>…</dt><dd>…</dd></dl>`.
5. **Custom heading ids:** trailing `{#id}` (optionally with spaces before it) on ATX/setext headings sets `id="id"` and is removed from the visible text, TOC and search text. `\{#id}` is literal. Allowed id characters: letters, digits, `_`, `-`, `:`, `.`. **Reserve explicit ids first** so auto-slugs (`install-steps`, `install-steps-1`) never collide with them; duplicate explicit ids on one page → `MD2S013` (first wins, later ones get an auto slug). Fragment validation (`MD2S005`) must treat explicit ids as valid targets and stay case-sensitive. Implement by scanning from the end of the heading's last text token (`rfind("{#")`), not with a backtracking regex.
6. **`[TOC]` marker** (`toc_marker`, `toc_depth` default `[2, 3]`): a paragraph consisting only of `[TOC]` (case-insensitive) becomes `<nav class="toc-inline" aria-label="Table of contents"><ul>…</ul></nav>` built at render time from `page.headings` (explicit ids honored, nesting by level). Also accept `[[toc]]` **only when the wikilink resolver finds no page named `toc`** (then no `MD2S004`). Markers inside code are untouched; no headings in range → nothing emitted.
7. **Code-fence info strings:** hand-written parser (no regex backtracking, bounded length) for: first token = language (also `lang{1,3}` attached form), `title="x"`/`title='x'`, `{2,4-6}` and `hl_lines="2 4-6"`, `showLineNumbers`, `linenums="N"` (start). Unknown `key=value` pairs are ignored silently. Store highlight specs as **intervals**, clamp to the block's real line count (a `1-99999999` range must not allocate).
   - Markup per PRD §5: `<div class="code-block" data-lang=… [data-line-numbers="true"] [data-line-start="N"]>`, optional `<div class="code-title">`, each highlighted line wrapped with the exact attribute `class="hll"` (and nothing else carries it).
   - Line numbers **must not be copied**: render them with CSS counters or `aria-hidden` spans with `user-select: none`, and make the Copy button read text from the code lines only (test with the browser suite or a DOM-text unit test).
   - Fences larger than `max_highlight_bytes` keep working: plain `<pre><code>` fallback **but still honor title/line numbers**.
8. **Search/TOC/text extraction** ignore `{#id}` markers and keep emoji/mark text searchable.
9. **Docs:** new `docs/markdown-extensions.md` (every syntax above with copy-pasteable examples and the config switches), update `docs/configuration.md`, `docs/link-resolution.md` (custom ids), `CHANGELOG.md`.

## Tests
- Manifest cases for the seven features pass (add them to `tests/implemented_features.txt` when done).
- Unit tests per rule: boundary characters, nesting inside emphasis/links/headings/lists/tables/blockquotes, escapes, Unicode, empty input, CRLF.
- **Linearity:** register each new rule in `tests/stress/test_redos.py` with adversarial families (`http` ×100k, `www.` ×50k, `@` ×100k, `=` ×100k, `~`/`^` alternating, `:` ×100k, `{#` ×50k, `[TOC` ×50k, 1M-char fence info string, `{1-99999999}`); the registration test must stay green.
- **Hypothesis:** extend `markdown_text()` with these constructs; all 10 properties still hold.
- **Stress corpus:** add the constructs to `mixed_site()`; rerun `pytest -m stress --stress-profile quick`.
- **Real-world ratchet:** rerun `-m realworld --update-baseline`; show the diff — only decreases (expect `vuejs` `MD2S005` and `syntax_leak` for `{#…}` to drop). Never raise a number.

## Acceptance criteria
- [ ] All seven feature groups pass in the manifest; features registered.
- [ ] No regression in goldens for pages without the new syntax (byte-identical).
- [ ] Linearity tests pass for every new rule; stress quick profile green.
- [ ] Copy button yields code without line numbers (evidence in report).
- [ ] `docs/markdown-extensions.md` exists, builds clean under `--strict`.
- [ ] `ruff` + tests green.

## Out of scope
Admonitions/containers/tabs (24), math (25), VitePress `// [!code …]` comment markers (COULD, skip), attribute syntax beyond `{#id}`.

## Commit / handoff
One commit per feature (`feat(markdown): bare-url autolinks`, `feat(markdown): custom heading ids`, …) → push → report (include ratchet diff and measured stress numbers).
