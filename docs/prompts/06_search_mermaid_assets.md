# Prompt 06 — Search, Mermaid, and asset emission

**Goal:** offline full-text search that works from `file://`, vendored Mermaid loaded only where needed, and the asset emitter that writes static files and planned copies to the output dir.
**Depends on:** 04, 05. **Read first:** `AGENTS.md`, `PRD_v1.2.md` §4, §6.6 (Mermaid), §6.7.
**Time box:** ~2 h.

## Modules/files you own
`search.py`, `assets.py`, `static/js/search.js`, `static/js/mermaid-init.js`, `static/vendor/mermaid.min.js`, `THIRD_PARTY_LICENSES.md`.

## Tasks
1. **Index builder `search.py`:** `build_index(site) -> list[dict]` with one entry per **non-draft** page: `{"t": title, "u": out_rel posix, "h": [[text, id], …], "b": body_text[:search.body_chars]}` (short keys keep the file small). Sorted by `u`. Respect a front-matter `search: false` opt-out.
2. **Emit as JavaScript, not JSON:** `assets/search-index.js` containing exactly `window.__MD2SITE_INDEX__=[…];` (compact JSON, `ensure_ascii=False`, escape `</script` and U+2028/2029 safely). **Reason: `fetch()` of local JSON fails on `file://`.**
3. **`search.js` (vanilla, deferred):**
   - Opens on **Ctrl/Cmd+K** and on the header `#search-open` button (enable it only if search is enabled). Closes on Esc / backdrop click.
   - **Lazy-load** the index on first open by injecting a `<script src="{root}assets/search-index.js">` (read `root` from `<meta name="md2site-root" content="…">` that Prompt 05's base template must provide — add it if missing). Show a "Loading…" state; handle script load failure with a visible message.
   - Matching: lowercase, split on non-word characters (unicode-aware), **prefix** match per query token, all tokens must match somewhere (AND). Scoring: title match ≫ heading match ≫ body match; boost exact-prefix at word start; slight boost for shorter paths. Show top 10; each result has title, breadcrumb-ish path, and a body snippet (≈ 120 chars around the first body match) with matches wrapped in `<mark>` (build DOM nodes, never `innerHTML` with raw text → no XSS).
   - Heading hits link to `page.html#id`.
   - Accessibility: `role="dialog"` + `aria-modal`, labelled input (`role="combobox"` + `aria-controls`, results `role="listbox"`/`option`, `aria-activedescendant`), focus trap, restore focus on close, ↑/↓/Enter navigation, `prefers-reduced-motion` respected.
   - Navigation uses relative URLs built from `root`; results must work on `file://`.
4. **Mermaid:**
   - Vendor **one pinned release** of Mermaid (exact version, **≥ 2 weeks old**) as `static/vendor/mermaid.min.js` using the **UMD/IIFE browser bundle** (not ESM). Obtain with `npm pack mermaid@<version>` then copy `dist/mermaid.min.js`, or download the same file from the pinned release. Record the version, source URL and SHA-256 in `THIRD_PARTY_LICENSES.md` along with Mermaid's MIT license text. Do **not** add a CDN `<script>`.
   - `mermaid-init.js`: for every `pre.mermaid`, read the source from `data-src`, call `mermaid.initialize({startOnLoad:false, securityLevel:'strict', theme: dark? 'dark':'default'})`, render each block to SVG, and **re-render on theme change** (listen for a custom `md2site:themechange` event that `app.js` dispatches — add the dispatch to `app.js` if missing). On render failure keep the source visible in a `<pre>` with a small "Diagram failed to render" note and the error in `title`.
   - Only pages with `_has_mermaid` include the two scripts (vendor first, then init). Respect config `mermaid: false` (blocks then render as plain code).
5. **`assets.py`:** `emit_static(config, out_dir) -> list[Path]` copies `static/css`, `static/js`, `static/vendor` (only if any page needs Mermaid) into `out_dir/assets/`, writes `pygments.css` (from Prompt 03's helper) and `search-index.js`; copies `custom.css` from the docs dir if present; `emit_copies(site, out_dir)` performs the planned `AssetCopy` list from Prompt 04. **Skip writes when the destination already has identical content** (compare bytes/hash) so mtimes stay stable. Return what was written for the build report.
6. **No stale files:** after emit, remove files in `out_dir` that this build did not produce (keep a manifest at `out_dir/.md2site-manifest.json`, sorted, no timestamps). Never delete anything outside `out_dir`; refuse if `out_dir` is the docs dir or the repo root.

## Tests
- Index: one entry per page, drafts excluded, `search: false` honored, truncation, deterministic ordering, valid JS (parse the emitted payload with `json.loads` after stripping the wrapper), safe escaping of `</script>` and U+2028.
- Static emit: expected files present; Mermaid vendor file only when needed; `custom.css` copied; idempotent (second emit writes nothing — assert via mtimes or a returned "written" list); stale file removal; refusal to clean a dangerous out_dir.
- Template check (from Prompt 05 renderer): pages with Mermaid include vendor→init scripts in that order; others include neither; no CDN URLs anywhere.
- JS logic that can be tested without a browser (tokenizer/scorer) lives in a tiny isolated function; if you want a unit test for it, use plain `node --test` **only if Node is already available**, otherwise skip and cover it in the manual checklist (Prompt 11).

## Acceptance criteria
- [ ] Ctrl/Cmd+K search returns correct results from a `file://` page (no console errors, no network requests).
- [ ] A page with a ` ```mermaid ` block renders an SVG on `file://`, and re-renders correctly after toggling the theme.
- [ ] The built site contains no `fetch(`, no module scripts, no external URLs.
- [ ] Output of a second build is byte-identical and rewrites nothing.
- [ ] `ruff` + tests green.

## Out of scope
CLI wiring, watch mode, README.

## Commit / handoff
`feat(search): static js index + modal`, `feat(mermaid): vendored lazy diagrams`, `feat(assets): emitter with stale cleanup` → push → report (state the pinned Mermaid version and bundle size).
