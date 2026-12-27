# Prompt 48 — Sortable/filterable tables, persistent checklists, abbreviations and glossary

**Goal:** make three "almost there" features actually work. v0.4 verified: `{ .sortable }` adds a CSS class and **nothing sorts**; task-list checkboxes are inert; `*[HTML]: …` abbreviation definitions **leak as literal text**.
**Depends on:** 45. **Read first:** `AGENTS.md`, `00_V05_CONTEXT.md`, `PRD_v0.5_delta.md` §3 (`site_id`, `interactive_tasks`, `glossary`, `tables`), §5 (tables, checklists, abbreviations), §7; fixtures `interactive`; `attrs.py`, `markdown.py`, deflist handling.
**Modules you own:** new `ext_tables.py`, new `ext_tasks.py`, new `ext_abbr.py`, `markdown.py` (registration), `static/js/components.js` (sort/filter/tasks/abbr popover), `static/css`, `search.py` (text extraction), `config.py`.
**Time box:** ~3.5 h.

## Part A — tables
1. **Markup (build time).** A table followed by `{ .sortable }` / `{ .sortable .filterable }` gets `<table class="sortable" data-sortable="true">` (`class="sortable filterable"` + `data-filterable="true"`), **every `<th>` gets `scope="col"` as its first attribute**, and a filterable table is preceded by `<div class="table-tools" hidden><input class="table-filter" type="search" aria-label="Filter rows" placeholder="Filter rows"></div>` plus a visually-hidden `aria-live="polite"` status element. Tables above `tables.sortable_max_rows` (5000) are left static with an `info`. Plain tables are untouched.
2. **JS (progressive).** Un-hide the tools; wrap each header's content in a `<button type="button" class="sort-btn">` (created at runtime so no-JS markup stays plain) with `aria-sort` on the `<th>`; click/Enter/Space cycles ascending → descending → original order. **Stable sort**, type detection per column (numbers incl. thousands separators and units like `12ms`/`3.5%`, ISO dates, versions `1.10 > 1.2`, else locale-insensitive `localeCompare` with `numeric: true`); `data-sort-value` on a cell (authored via raw HTML) overrides. Filter = debounced (120 ms) case-insensitive substring match across visible text; announce "N of M rows"; empty result shows a "No matching rows" row. Never mutate cell content; keep row identity (don't rebuild `innerHTML`). Respect `prefers-reduced-motion` (no animations anyway). Large tables: sort 5,000 rows ≤ 150 ms, filter ≤ 50 ms.

## Part B — interactive checklists
3. **Opt-in** with `{ .interactive }` after a task list (or `interactive_tasks: all`; `off` disables the feature). Markup per PRD §5: `<ul class="contains-task-list interactive" data-interactive-tasks="true">`; each checkbox keeps `disabled` (no-JS = static) and gains `data-task-id` = first 8 hex of `sha1(page rel path + list index + normalised item text + occurrence index)`.
4. **JS:** enable the checkboxes; persist state to `localStorage` under `md2site-tasks:<site_id>:<page out path>` as a map `{taskId: bool}`; on load, apply stored state **only for ids that still exist** (ignore stale ids); `storage` events sync tabs; failures (private mode, quota) degrade to non-persistent with a one-time visible hint. Toolbar after the list: "Copy checked as Markdown" (uses `window.md2site.copyText`; output reproduces the list with current `[x]`/`[ ]` states and original nested structure) and "Reset". Document that `file://` storage scoping differs by browser and that state is per-browser, not shared. `site_id` default = first 8 hex of sha1(`site_title` + `site_url`); validate custom values.

## Part C — abbreviations and glossary
5. **Page-local definitions:** `*[ABBR]: Expansion` lines (python-markdown syntax; allowed anywhere, typically at the end; blank-line separated or adjacent) are **removed from output** and define whole-word, **case-sensitive**, Unicode-aware matches. Wrap occurrences in `<abbr title="Expansion">ABBR</abbr>` (exact markup — no extra attributes) in paragraphs, list items, table cells and blockquotes; **not** in headings, links, code, `abbr`/`kbd`, `dt`, image alt text, front matter, or inside already-wrapped text. `HTMLs`/`xHTML` do not match `HTML`. Longest term first at the same position. Definitions without a matching occurrence are silent; malformed definitions (`*[]:`, missing colon) stay literal with `MD2S025` info-level note (use `warning` only for a definition that *would swallow the page*, i.e. duplicates with different expansions → `MD2S025`, last wins).
6. **Site glossary (`glossary: "glossary.md"`):** terms come from the definition list (`<dt>` + first `<dd>`'s plain text) on that page. Each glossary term is wrapped on the **first occurrence per page** only (`glossary_all: true` in front matter of a page makes it wrap all occurrences); page-local definitions override glossary entries of the same term; the glossary page itself and pages with front matter `glossary: false` are skipped. Cap 5,000 terms (extras ignored with `MD2S021` info).
7. **Matcher:** a single-pass **linear scanner** over text tokens using a trie (or equivalent) keyed on first characters — **no regex alternation of terms** (it degrades with thousands of terms). Budget: 5,000 terms × 1,000 pages ≤ 4 s total build. Cache the compiled trie per build.
8. **JS enhancement:** `components.js` adds `tabindex="0"` to `abbr[title]` and shows a small popover on hover/focus/tap with the expansion (dismiss with Esc/blur; `aria-describedby`; native `title` remains as fallback). The markup the manifest asserts must stay exactly `<abbr title="…">TERM</abbr>`.
9. **Docs:** `docs/markdown-extensions.md` (tables, checklists, abbreviations/glossary with examples; the persistence/privacy note), `docs/glossary.md` example, `docs/configuration.md`, `docs/components.md` (generated), `CHANGELOG.md`.

## Tests
- Manifest `interactive`: all cases pass → register `sortable_tables`, `interactive_checklists`, `abbr`, `glossary`.
- Unit: attr-list attach to tables; `th` attribute order with alignment colons (`:---:` → `scope="col"` first, `style` after); task-id stability across rebuilds and rename-safety (same text, same index ⇒ same id), duplicates; abbreviation boundary matrix (punctuation, apostrophes, hyphens `HTML-5`, digits, CJK adjacency, emoji), skip contexts, overlapping terms, definitions in code fences (ignored), glossary vs local precedence, first-occurrence logic across inline tokens.
- **Zero cost:** pages without these constructs byte-identical; `components.js` not loaded without them.
- **Linearity:** register the abbreviation scanner and glossary trie in `test_redos.py` (1 MB of `A`s with 5,000 terms; terms sharing long prefixes; pathological overlapping terms); stress cases `glossary_5000x1000`, `table_5000_rows_build`; Hypothesis: abbr wrapping is idempotent and never changes visible text content (strip tags ⇒ equals original text).
- **Browser (Prompt 30 suite):** sorting (numeric/date/version/text, stability, `aria-sort`, keyboard), filter + live region, 5,000-row timing assertions, checklist persistence across reload/second tab, stale-id handling, "Copy checked as Markdown" output, abbr popover on focus/hover/tap, no-JS rendering (JS disabled context) leaves readable static content, axe clean in both themes.

## Acceptance criteria
- [ ] All four features pass manifest + browser tests; registered.
- [ ] No table/list/text is modified when the opt-in is absent (zero-cost evidence).
- [ ] Glossary scanner is linear (test) and meets the 4 s budget with ≥ 20 % headroom.
- [ ] Persistence limits documented; storage failures handled.
- [ ] `ruff` + tests + stress quick + browser green; `md2site build docs --strict` clean.

## Out of scope
Server-side persistence, multi-user sync, column resizing, pagination of big tables, formulas, CSV import into tables.

## Commit / handoff
`feat(tables): sortable and filterable`, `feat(tasks): persistent interactive checklists`, `feat(abbr): abbreviations and glossary` → push → report (timings, zero-cost proof, axe output).
