# Prompt 22 — Scalability and performance: kill the quadratics

**Goal:** make md2site scale linearly, using the stress suite from Prompts 20–21 as the judge. Fix: whole-tree sidebar on every page (1.9 GB of HTML for 4,000 tiny pages), per-link suggestion cost, ambiguous-wikilink recomputation, superlinear inline scanning, front-matter memory, and diagnostics flooding.
**Depends on:** 19–21. **Read first:** `AGENTS.md`, `00_V03_CONTEXT.md`, `PRD_v0.3_delta.md` §2, §3 (`nav_mode`, `search.shard_threshold_bytes`, `max_diagnostics_shown`), §7; `findings/PREPACK_FINDINGS.md` §1–2; `tests/stress/budgets.toml`.
**Modules you own:** `render.py`, `nav.py`, `templates/partials/nav.html`, `static/js/nav-tree.js` (new), `static/js/app.js` (nav parts), `search.py` + `static/js/search.js`, `links.py` (caches/suggestions only), `wikilinks.py`, `frontmatter.py`, `diagnostics.py`, `cli.py` (human report), `build.py`.
**Time box:** ~4 h.

## Method (mandatory order)
1. **Profile before changing anything.** `cProfile` the cases `scale_1000`, `flat_2000`, `links10k_tree3k`, `wikilink_ambig`, `fm_unclosed5mb`, `embedopen30k`, `brackets200k`. Put the top-10 cumulative hotspots per case in your report. Fix in descending order of cost; re-measure after each fix and note the delta in the commit message.
2. After each fix run `pytest -m stress --stress-profile quick`; remove the matching `known_issue = "22"` from `budgets.toml` as soon as a strict-xfail starts passing (it will fail loudly until you do).

## Tasks
1. **Windowed navigation** (`nav_mode`: `auto` | `full` | `windowed`; `auto` uses `full` up to `nav_window_threshold` pages, default 150).
   - `full` must produce **byte-identical** output to v0.2 (goldens untouched).
   - `windowed`, per page: render the **ancestor chain** expanded (each ancestor's children are its siblings-of-the-path), mark `aria-current` and `open` as before; every other directory renders only `<details>` + `<summary>` (linking to its index page) with `data-nav-id`, **children omitted**. For a directory with more than `nav_sibling_limit` (default 50) children, show a window of ±25 around the current page plus "… N more" linking to the directory index.
   - **No-JS fallback:** in windowed mode, synthesize an `index.html` for every directory that lacks an index page (title from the folder name; lists its children; flagged `synthetic` so Prompts 26/27 can exclude it from sitemap/llms). Every page remains reachable from the sidebar or a directory index without JavaScript.
   - **JS enhancement:** `static/js/nav-tree.js` loads `assets/nav-data.js` lazily (script injection; `window.__MD2SITE_NAV__ = compact tree`) the first time a collapsed `<details>` is toggled or "show all" is pressed, then builds that directory's children from the same markup contract. Keyboard accessible, `file://` safe, ≤ 10 KB of JS.
   - **O(depth × window) per page:** pre-render each node's `<li>` once with a root-prefix placeholder (e.g. `\x00ROOT\x00`) and substitute the page's `root` with a single `str.replace`; only the ancestor chain is rendered dynamically. Precompute `flatten`, prev/next, parent map, and per-page TOC **once per build**. After the change, no function in the profile may be O(n) per page.
   - **Budgets:** average page HTML at 4,000 pages ≤ 60 KB (flat-directory case ≤ 100 KB); total ≤ 250 MB; slope of output bytes ≤ 1.2.
2. **Suggestion index** (`links.py`): build once per build a trigram inverted index over known page/file paths; for each broken link shortlist ≤ 20 candidates by trigram overlap (plus same basename / same directory), then run `difflib.get_close_matches` on the shortlist; memoize by missing-target string. **Quality gate:** on `site_broken`, `vitepress_links`, and 200 seeded random typos over a 1k-file tree, the new top-1 suggestion agrees with the old exhaustive `difflib` result in ≥ 95 % of cases (write this as a test). Budget: 10k links (5k broken) over 3k files ≤ 10 s.
3. **Wikilink resolution cache:** memoize `(source directory, normalized target)` → result; compute the nearest-candidate tie-break once. Budget: 10k ambiguous wikilinks × 300 candidates ≤ 3 s.
4. **Inline-rule linearity:** make the wikilink/embed inline rule O(n) on unclosed delimiters (e.g. precompute the last `]]` position in the inline source once; fail fast when the cursor is past it). Re-profile `[` × 200k: if the remaining cost is inside `markdown-it-py` itself, document it with the profile and either add a bounded fallback (e.g. treat runs above `max_inline_run` as literal text with a diagnostic) or relax that one budget with evidence in `docs/decisions.md` — never silently. Budgets: `![[x` ×30k, `[[` ×50k, `[` ×200k ≤ 0.5 s each.
5. **Front matter:** scan line-by-line, stop at the first closing delimiter, never copy the whole file; if no closing delimiter appears within `max_front_matter_bytes` (default 256 KB) treat the file as having **no front matter**, keep the body intact, and emit `MD2S009` ("unterminated front matter"). Budget: 5 MB unclosed ≤ 1.5 s and ≤ 200 MB RSS.
6. **Diagnostics volume:** collection stays O(1) per diagnostic. Human output prints at most `max_diagnostics_shown` (default 200) per code, groups repeats of the same `(file, target)` as "+N more on this page", and ends with an accurate summary; `--json` stays **complete** (no truncation, same schema).
7. **Search sharding:** when the index exceeds `search.shard_threshold_bytes` (default 400,000), emit `assets/search-index-meta.js` (titles, URLs, headings) and `assets/search-body-N.js` shards (~200 KB each); the client searches meta immediately on first open, then loads bodies in the background and re-runs the active query as each arrives. Below the threshold the single `search-index.js` is unchanged (byte-identical). Budget: meta payload ≤ 150 KB at 1,000 pages. Keep `search.max_index_bytes` behaviour.
8. **Incremental `watch`:** profile a single-page edit at 1,000 pages. Target ≤ 150 ms end-to-end (re-render the page, update search shards touched, signal reload). Add `test_incremental_latency` to the stress suite. If a target is unattainable, record measurements and the reason in `docs/decisions.md` and set an honest budget.
9. **Pygments/template hygiene:** lexer and formatter caches, one compiled Jinja template per build, no repeated `Path.resolve()`/`stat` in hot loops (use the scan's `exists` set).
10. **COULD — `--jobs N|auto`:** process-pool parse/highlight with ordered results so output is byte-identical to `--jobs 1` (prove with `tree_hash`); default 1. Skip if time is short and note it in `docs/TODO.md`.
11. **Docs:** `docs/architecture.md` (new nav model, caches, shards), `docs/configuration.md` (`nav_mode`, `nav_window_threshold`, `nav_sibling_limit`, `max_front_matter_bytes`, `max_diagnostics_shown`, `search.shard_threshold_bytes`), `CHANGELOG.md`.

## Tests
- Output-equivalence: for `site_full` and repo `docs/`, `nav_mode: full` is byte-identical to v0.2 goldens; `auto` below the threshold is identical to `full`.
- Windowed-nav correctness: every page reachable without JS (crawl from the root through sidebar links + synthetic indexes); `aria-current` exactly once; ancestors `open`; sibling window and "… N more" correct at both ends of a long directory; deterministic output.
- Nav JS logic that can be tested without a browser lives in pure functions; otherwise cover with the optional browser test (Prompt 21): expand a collapsed directory, expand-all in a flat directory, keyboard operation.
- Search shards: results with shards equal results from the single index for a set of 50 queries (write a small Python reference scorer or use the browser test).
- Suggestion-quality, wikilink-cache, front-matter, and diagnostics-truncation tests as described above.
- Stress: all former strict xfails now pass; slopes within limits.

## Acceptance criteria
- [ ] `pytest -m stress --stress-profile quick` green with **no** remaining `known_issue = "22"` entries (any exception documented with evidence).
- [ ] `full` profile: 1,000 / 2,000 / 4,000 / 8,000 pages build in ≤ 1.5 / 3 / 6 / 14 s on the reference machine (state its specs), time slope ≤ 1.35, output-bytes slope ≤ 1.2.
- [ ] Small-site output unchanged (goldens pass untouched); `md2site build docs --strict` clean.
- [ ] Real-world: `vuejs/docs` pinned build ≤ 3.0 s or ≥ 30 % faster than before this prompt (report both numbers); update ratchet baselines (only downward).
- [ ] `baseline.json` updated with the new measurements; report includes a before/after table for every case that was a known issue.
- [ ] `ruff` + tests green.

## Out of scope
New syntax or site features. Changing link semantics (Prompt 19 owns them).

## Commit / handoff
One commit per fix with the measured delta in the message (`perf(nav): windowed sidebar (4000 pages: 465 KB → 38 KB/page)`, …) → push → report (profiles, before/after table, decisions made).
