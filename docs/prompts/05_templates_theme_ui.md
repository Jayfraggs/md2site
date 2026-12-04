# Prompt 05 — Templates, theme, and reader UI

**Goal:** the reading experience: layout, sidebar, TOC, theme tokens, flicker-free light/dark, copy buttons, responsive and accessible — all working from `file://`.
**Depends on:** 02, 03. **Can run in parallel with:** 04 (use placeholder hrefs; don't touch `links.py`). **Read first:** `AGENTS.md`, `PRD_v1.2.md` §4, §6.2 (sidebar/TOC/prefixes), §6.5, §6.6.
**Time box:** ~2 h.

## Modules/files you own
`render.py`, `templates/**`, `static/css/**`, `static/js/theme-init.js`, `static/js/app.js`. (Search UI and Mermaid are Prompt 06.)

## Hard constraints (from the Principles)
Relative URLs only, built from the page's `root` prefix · no `<base>` · classic `<script defer>` only, no modules · no network requests at runtime · system fonts by default · every nav link points at an explicit `.html` file · output deterministic.

## Tasks
1. **`render.py`:** `render_page(site, page, body_html) -> str` using one cached `jinja2.Environment` (`PackageLoader`, `autoescape=True`, `StrictUndefined` in tests). Provide template context: `site_title`, `page` (title, headings), `root` (from `paths.root_prefix`), `nav` (tree with an `is_current`/`is_open` flag per node computed for this page), `breadcrumbs`, `prev`/`next`, `toc` (H2/H3 only), `has_mermaid`, `theme` config, `search_enabled`.
2. **Templates:** `base.html` (head, skip link, header, sidebar, main, footer, scripts), `page.html`, and `partials/` for `nav.html` (recursive macro), `toc.html`, `breadcrumbs.html`, `prevnext.html`. Landmarks: `<header>`, `<nav aria-label="Documentation">`, `<main id="content">`, `<nav aria-label="On this page">`.
3. **Sidebar:** `<details>/<summary>` tree (no JS needed); ancestors of the current page `open`; current page link has `aria-current="page"`. Folder with an index page: summary text is a link to that index.
4. **Theme injection:** at render time generate a `<style>` block: `:root { --bg-primary:…; --bg-sidebar:…; --text-primary:…; --accent:… }` for light and `[data-theme="dark"] { … }` (accent uses `accent_color_dark`), plus `--font-sans`, `--font-mono`, and `color-scheme`. Derived tokens (`--border`, `--text-muted`, `--bg-code`) use sensible defaults or `color-mix()` with fallbacks.
5. **No-flash theme script:** `theme-init.js` is **inlined** in `<head>` before any CSS paint-dependent content. Logic: read `localStorage["md2site-theme"]` in try/catch (values `light|dark|system`), fall back to `config.theme.default_mode`; resolve `system` with `matchMedia('(prefers-color-scheme: dark)')`; set `document.documentElement.dataset.theme`. Header toggle (in `app.js`) cycles/toggles and persists, and updates `aria-pressed`/label. Listen for system-theme changes when mode is `system`.
6. **CSS (`static/css/md2site.css`)** — no frameworks, one file, mobile-first:
   - Grid layout: sidebar (≈ 280 px) / content (max ≈ 75 ch) / TOC (≈ 220 px, hidden < 1100 px).
   - Mobile: sidebar becomes a drawer toggled by a header button (checkbox-or-`<button>` + small JS; must work without hover).
   - Typography scale, tables inside `.table-wrap` (horizontal scroll), `.callout-*` variants with icon-free accessible color + border, task list styling, footnotes, heading `.anchor` visible on hover/focus, `.broken-link` (dashed red underline + title), `.external` indicator (subtle arrow via CSS), `kbd`, blockquote, `hr`.
   - `.code-block`: horizontal scroll, language label from `data-lang`, copy button positioned top-right, visible on focus.
   - Pygments CSS is **generated** (`markdown.pygments_css`) and written to `assets/pygments.css` by the emitter (Prompt 07); link it before `md2site.css`.
   - `custom.css` (if present in docs_dir) is linked **last**.
   - `:focus-visible` outlines, `prefers-reduced-motion` respected, **print stylesheet** (hide sidebar/TOC/header/copy buttons, black on white, show link URLs for `.external`).
7. **`app.js` (vanilla, no deps, `defer`):** theme toggle; copy buttons attached to every `.code-block pre` (use `navigator.clipboard.writeText`, fallback to a hidden `<textarea>` + `document.execCommand('copy')`; announce "Copied" via `aria-live`); TOC scrollspy with `IntersectionObserver`; mobile drawer; **`source_link_mode: auto` swapper** — on `location.protocol` other than `file:` and hostnames other than `localhost`/`127.0.0.1`/`[::1]`, replace `href` with `data-remote` for every `a[data-remote]`.
8. **Landing page:** if the site has no root index, render a generated landing page (title, short intro, top-level sections as cards) using a `landing.html` template.
9. **Hooks that Prompt 06 depends on (do these now):** `base.html` must include `<meta name="md2site-root" content="{{ root }}">` in `<head>`, and `app.js` must dispatch `document.dispatchEvent(new CustomEvent('md2site:themechange', {detail: {theme}}))` every time the effective theme changes (toggle, system change, initial load).
10. **Stubs for Prompt 06:** the header has a search button (`<button id="search-open">`, disabled/hidden until 06 enables it via `search_enabled`), and `base.html` conditionally includes the Mermaid scripts when `has_mermaid` (markup only; the files arrive in 06).

## Tests
- Render a fixture page through `render_page` and assert: correct `root` in every asset/nav `href` for pages at depth 0, 1, 3; no `href="/`, `src="/`, `<base`, `type="module"`, `fetch(` in output; `aria-current` exactly once; ancestors `open`; skip link present; inline theme script appears **before** the stylesheet link; accent/dark tokens injected; `custom.css` link last when present.
- Jinja environment test with `StrictUndefined` (no missing variables).
- Determinism: render twice → identical.
- A small Node-free JS sanity check is optional; if you add any JS test tooling, justify it in `docs/decisions.md` (prefer none).

## Acceptance criteria
- [ ] Opening a rendered page from disk (`file://`) shows sidebar, content, TOC, working theme toggle with **no white flash** on reload in dark mode.
- [ ] Copy button works on `file://` (clipboard API or fallback).
- [ ] Mobile width (≈ 375 px) is usable: drawer opens/closes, nothing overflows horizontally.
- [ ] Tab order is sensible; every interactive control is keyboard-operable and labelled.
- [ ] `ruff` + tests green.

## Out of scope
Search modal and index, Mermaid JS, link rewriting, file emission/CLI.

## Commit / handoff
`feat(ui): templates, theme tokens, sidebar, toc, copy button` → push → report (include a note on how to eyeball the result).
