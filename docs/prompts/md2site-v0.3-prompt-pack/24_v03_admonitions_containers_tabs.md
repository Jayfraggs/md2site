# Prompt 24 — Admonitions, containers and content tabs

**Goal:** render the block syntaxes real docs use: MkDocs `!!!`/`???`, VitePress `:::`, and `=== "Tab"` content tabs — all progressive-enhancement safe.
**Depends on:** 23. **Read first:** `AGENTS.md`, `00_V03_CONTEXT.md`, `PRD_v0.3_delta.md` §4 (`MD2S015`), **§5 (callout and tab markup contracts — exact shapes are asserted)**, §6.
**Modules you own:** new `ext_blocks.py`, `markdown.py` (registration + existing alert rule), `static/css/md2site.css` (callouts, details, tabs, print), `static/js/app.js` (tabs), `search.py` text extraction.
**Time box:** ~3 h.

## Manifest features to turn green
`admonitions`, `containers`, `tabs`, `code_group` (COULD) — `tests/fixtures/mkdocs_syntax/expected.json`.

## Tasks
1. **Unify callouts.** GitHub alerts (existing), `!!!`, `???`, `???+`, and `:::` all emit the contract in PRD §5: `<div class="callout callout-{kind}" role="note" data-callout="{original-type}">` with optional `<p class="callout-title">`, or `<details class="callout callout-{kind}" data-callout="…" [open]><summary class="callout-title">`. Use the **type → kind mapping table** from PRD §5; unknown types → `note` with `data-callout` preserving the original name. Update the existing GitHub-alert renderer to add `data-callout` (an intentional markup change: update goldens and say so in `docs/decisions.md`).
2. **MkDocs admonitions** — `!!! type "Title"`, `!!! type` (default title = capitalized type), `!!! type ""` (no title element), `??? type "Title"` (collapsed `<details>`), `???+` (open). Body is the 4-space-indented block (nested admonitions, lists, fences, tables must work). Ignore `inline`/`end` modifiers silently. Check whether the installed `mdit_py_plugins.admon` covers `!!!`; extend or wrap it for `???`/`???+` and the empty-title form rather than rewriting from scratch, **if** it passes the manifest and linearity tests.
3. **VitePress containers** — `::: type [Title]` … `:::`, colon fences of length ≥ 3 where the closer must be ≥ the opener (so `::::` can nest `:::`). `details` → collapsible `<details>` with `data-callout="details"` and kind `note` (title from the line, no default). `info` → `note`; `danger` → `caution` (`data-callout="danger"`). Unknown names behave like admonitions (kind `note`), **except** `v-pre` and `raw`, which render a transparent `<div class="container-raw">` with no title. Use `mdit_py_plugins.container` where it fits.
4. **`MD2S015` unterminated block:** a `:::` container (or any block construct that auto-closes at end of document) emits `MD2S015` at the opening line, still renders as if closed. Nesting deeper than the Markdown engine's limit degrades to literal text with one diagnostic (no recursion error, no traceback).
5. **Content tabs** — `=== "Label"` groups (consecutive `===` blocks at the same indent form one group; any other block ends the group). Emit the tab contract in PRD §5 with **deterministic ids** (`sha1(page rel path + group index + label)[:8]`). Nested tabs and fences inside panels work; duplicate labels in one group get distinct ids.
   - **No-JS:** every panel visible, `data-label` shown as a heading via CSS (`.tabs:not([data-ready])`). **With JS** (`app.js`): set `data-ready`, `hidden` on inactive panels, roving `tabindex`, Left/Right/Home/End keyboard support, `aria-selected` kept in sync; selecting a label selects the same label in other groups on the page and remembers it in `localStorage` (try/catch, key `md2site-tabs`) — **SHOULD**. Print stylesheet shows all panels with labels.
6. **COULD — `::: code-group`:** fences with `[label]` meta (or the language name) become tabs using the same markup.
7. **Search/TOC text:** tab labels and all panel text are indexed; callout text indexed; titles included. TOC ignores callout titles.
8. **Docs:** extend `docs/markdown-extensions.md` (all four syntaxes, the type-mapping table, styling hooks via `data-callout`), `docs/theming.md` (callout/tab CSS variables), `CHANGELOG.md`.

## Tests
- Manifest cases pass (`admonitions`, `containers`, `tabs`, `code_group` if implemented; `unterminated-container` expects `MD2S015` at line 1).
- Unit tests: mapping table (every row), default titles, empty title, nested depth 5, admonition inside list item, container inside blockquote, tabs inside admonition and vice versa, tab group boundary rules, fences containing `:::`/`!!!`/`===` text (must not be parsed), Windows line endings, tab indentation vs spaces, 3-space "almost indented" body.
- **Linearity/hostile:** register `!!!`, `???`, `:::`, `===` rules in `test_redos.py` (50k lines of each; 10k unterminated openers; nesting depth 200; 10k-tab group). Stress `mixed_site()` and Hypothesis strategies gain these constructs; escaping property must hold for titles/labels containing `<script>` and quotes.
- **Browser smoke (optional suite):** tabs keyboard navigation, no-JS fallback (script blocking), print emulation shows all panels.
- **Real-world:** rerun `-m realworld --update-baseline`; the `syntax_leak` count for `!!! `, `??? `, `=== "`, `::: ` must drop to **0** for `mkdocs-material` and `vuejs/docs` (document any remaining pattern with the file/line). Only decreases.

## Acceptance criteria
- [ ] All four manifest features pass; registered in `tests/implemented_features.txt`.
- [ ] `mkdocs-material` and `vuejs/docs` pinned builds: leaked block syntax = 0 outside code (evidence: oracle output in the report).
- [ ] Pages without these constructs are byte-identical except `data-callout` on GitHub alerts (goldens updated, justified).
- [ ] Tabs work with JS disabled and from `file://`; keyboard support verified.
- [ ] Linearity + stress quick green; `ruff` + tests green; `md2site build docs --strict` clean.

## Out of scope
Math (25), image lightbox (28), VitePress components/Vue syntax, MkDocs `inline`/`end` admonition placement, `pymdownx` extensions other than tabs/details/admonitions.

## Commit / handoff
`feat(blocks): unified callouts with admonitions and containers`, `feat(blocks): content tabs` → push → report (leak oracle before/after, ratchet diff, decisions).
