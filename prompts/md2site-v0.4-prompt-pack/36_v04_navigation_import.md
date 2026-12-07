# Prompt 36 — Navigation import: `SUMMARY.md`, `mkdocs.yml`, `_sidebar.md`

**Goal:** honour the navigation that existing projects already maintain. v0.3 builds the Rust book's `SUMMARY.md` as an ordinary page and orders chapters alphabetically.
**Depends on:** 32 (YAML parser), 35 (includes may appear in nav files? no — but `.mdx` pages are nav targets). **Read first:** `AGENTS.md`, `00_V04_CONTEXT.md`, `PRD_v0.4_delta.md` §3 (`nav_from`, `nav_unlisted`), §4 (`MD2S020`), §5 (imported navigation); fixtures `mdbook_like`, `mkdocs_nav`; the existing explicit `nav` override (v0.2, Prompt 14).
**Modules you own:** new `navimport.py`, `nav.py`, `scanner.py` (nav files are not pages), `config.py`, `watcher.py` (watch nav files), `render.py` (labels).
**Time box:** ~3 h.

## Tasks
1. **`nav_from`:** `auto` (default) | `none` | `summary` | `mkdocs` | `sidebar` | a path. `auto` precedence: explicit config `nav` (v0.2) > `mkdocs.yml` in `docs_dir` then its parent > `SUMMARY.md` in `docs_dir` > `_sidebar.md` > none. Whatever wins is reported once at `-v`. The nav file is **never built as a page** and is excluded from search/llms/graph/sitemap, but is watched.
2. **`SUMMARY.md` (mdBook/GitBook) grammar:** nested bullet list of `[Title](path)` items (2- or 4-space or tab indentation, `-`/`*`); *prefix chapters* (links before the first list), *suffix chapters* (after the last list), `---` separators (visual separator in the sidebar), `# Part Title` headings (section headers), draft chapters `[Title]()` (kept as non-link labels + `info`), links to non-Markdown targets (kept as external-style links). Titles come from the nav file; pages use the nav label in the sidebar/breadcrumbs/prev-next but keep their H1 as the page title.
3. **`mkdocs.yml`:** parse `nav:` with the Prompt-32 YAML subset (the `mkdocs.yml` may use features outside the subset elsewhere — parse **only** the `nav` key robustly, ignore the rest silently; note unsupported constructs inside `nav` as `MD2S009`-style errors against `mkdocs.yml`). Supported entry forms: `- path.md`, `- Label: path.md`, `- Label:` + nested list, external URLs (`- Label: https://…`), and section labels without pages. `docs_dir:` in `mkdocs.yml` is honoured when it points at the current docs dir.
4. **`_sidebar.md` (Docsify):** same list grammar as `SUMMARY.md`.
5. **Resolution of entries:** nav paths resolve **relative to the nav file's directory** through the same page table (including `.mdx`, clean forms, aliases). Missing entry → `MD2S020` with the nav file's own line number and a `suggestion` (closest page path); the entry is rendered as a non-link label so the sidebar structure is preserved.
6. **Unlisted pages:** `nav_unlisted`: `append` (default; pages not in the imported nav go under a final collapsed group "Other pages" in directory order — keeps everything reachable) or `hide` (mkdocs-like: still built and searchable but not in the sidebar). Report the count at `-v`.
7. **Integration with v0.3/v0.4 machinery:** `nav_mode: windowed` works on imported trees (ancestor chain expanded; sibling windows; "… N more"); synthetic **section pages** are generated for imported groups that have no page of their own (list their children; flagged synthetic, excluded from sitemap/llms/search), so every page stays reachable without JS; prev/next and breadcrumbs follow the imported order; `md2site graph --orphans` ignores nav membership (a page linked only from nav is still an orphan unless configured otherwise — document).
8. **Corpus configs:** `rust-book` → `nav_from = "summary"`; `mkdocs-material` → `nav_from = "mkdocs"` (its `mkdocs.yml` is the parent of `docs`). Record resulting `MD2S020` counts as baselines (ratchet downward; investigate each cluster).
9. **Docs:** `docs/navigation.md` (formats, precedence, unlisted pages, windowed interplay), `docs/configuration.md`, `docs/adopting.md` (add mdBook/MkDocs recipes), `CHANGELOG.md`.

## Tests
- Manifests `mdbook_like` (`nav_summary`) and `mkdocs_nav` pass → register `nav_summary`, `nav_mkdocs`.
- Grammar tests: each list-indent style, mixed indentation errors, parts/separators/drafts, entries with spaces/Unicode/angle-bracket destinations, entries pointing at directories/index pages/anchors (`page.md#frag`), duplicate entries (second is a label + info), cycles impossible but deep nesting (depth 50), 5,000-entry nav in linear time, CRLF/BOM, nav file with front matter (ignored), `mkdocs.yml` with nav values using quotes/comments/anchors (`&x`) outside `nav`.
- Precedence matrix for `auto`; explicit `nav` override wins; `none` restores alphabetical.
- Windowed + imported nav: reachability crawl without JS, sibling windows, synthetic section pages.
- **Browser (Prompt 30 suite):** imported nav renders order, expansion works, `aria-current` correct.
- **Stress:** 8,000-page imported nav build within budget; Hypothesis: for any generated nav tree, every built page is reachable from the sidebar or a section page (property) and every `nav` entry maps to exactly one outcome (link/label + diagnostic).
- **Real-world:** `rust-book` sidebar follows `SUMMARY.md` (assert chapter order for ten chapters); `mkdocs-material` `MD2S020` explained; ratchet diff only decreases.

## Acceptance criteria
- [ ] `mdbook_like` nav cases and `mkdocs_nav` pass; features registered.
- [ ] Rust book chapter order equals `SUMMARY.md` (evidence in report); no page unreachable without JS.
- [ ] `MD2S020` diagnostics point at the nav file with correct lines and useful suggestions.
- [ ] Nav files never appear as pages/search results.
- [ ] `ruff` + tests + stress quick + browser green; `md2site build docs --strict` clean.

## Out of scope
`.pages` (awesome-pages), Docusaurus `sidebars.js` (JavaScript — document as a non-goal), Hugo menus, nav editing UI.

## Commit / handoff
`feat(nav): summary.md and sidebar import`, `feat(nav): mkdocs.yml nav import`, `feat(nav): unlisted-page handling and section pages` → push → report (Rust-book order evidence, `MD2S020` clusters).
