# Prompt 38 — Warm incremental builds (with an equivalence proof) and `--jobs`

**Goal:** make repeated builds near-instant without ever producing different output than a cold build, and add optional parallelism only if it actually pays.
**Depends on:** 37 (budgets/headroom), 35 (include dependencies), 36. **Read first:** `AGENTS.md`, `00_V04_CONTEXT.md`, `PRD_v0.4_delta.md` §3 (`cache`, `jobs`), §7, §9.5; `build.py`, `watcher.py`, `assets.py` (stale-file manifest).
**Modules you own:** new `cache.py`, `build.py`, `watcher.py`, `assets.py` (manifest interplay), `cli.py` (`--no-cache`, `clean`, `--jobs`), new `parallel.py`.
**Time box:** ~4 h.

## Part A — warm cache
1. **Location & safety:** `<output_dir>/.md2site-cache/` (inside the output dir, so it's git-ignored with `_site/`). Excluded from the stale-file cleaner, sitemap, llms, and `bundle`. Header file records md2site version, Python minor version, **config hash**, **template+static hash**, schema version; any mismatch → discard the whole cache (full rebuild). Every cache file is content-checked (hash trailer); corruption, truncation, or an unreadable cache is ignored silently-with-`info`, never fatal. Atomic writes (temp + rename); safe under two concurrent builds (last writer wins, no partial reads).
2. **What is cached per page** (keyed by source path): `source_sha256`, include-dependency hashes (Prompt 35), parsed summary (title, order, flags, aliases, tags, meta, headings, plain text, outgoing link table with raw targets/fragments/lines, anchors, math/mermaid flags) and the **final page HTML** together with a **dependency fingerprint**.
3. **Dependency fingerprint** = hash of everything that can change a page's output: its own source + include deps; config/template/static hashes; its nav fragment (in `full` mode the whole nav; in `windowed` mode the ancestor-chain fragment); prev/next/breadcrumb titles; for each outgoing local link: the target's `(out path, title for wikilink labels, exists)` and, for fragment links, the target's anchor-set hash; backlinks list (inbound sources and their titles) when enabled; tag/collection lists it appears in; alias table slice; `link_style`/prefix settings (covered by config hash). When in doubt, **include more** — over-invalidation is allowed, under-invalidation is a bug.
4. **Warm build algorithm:** (a) hash all sources (stat-based shortcut: mtime+size+inode matched to the cache, verified by hash when mtime is newer than the cache header); (b) load cached summaries for unchanged pages, **parse only changed pages**; (c) rebuild global indexes (nav, anchors, graph, search shards, sitemap, llms) from summaries; (d) compute fingerprints; reuse cached HTML on match, otherwise re-resolve + re-render that page; (e) emit with the existing hash-skip writer; (f) update the cache. Search shards/index regenerate only if any page's indexed content changed (compare per-page search-entry hashes).
5. **Equivalence is the product requirement:** the output tree of a warm build must be **byte-identical** to a cold build of the same inputs. Prove it with a Hypothesis **stateful test**: generate a random tree, then random operation sequences (edit body, edit title/order/tags/aliases/draft/hidden, add/remove/rename/move files, change an included file, edit config, change a link target, toggle `backlinks`/`nav_mode`), building warm after each step and comparing `tree_hash` against a cold build in a scratch dir. ≥ 500 sequences nightly, ≥ 50 in quick. Failures shrink to minimal sequences saved under `tests/stress/regressions/cache/`.
6. **CLI:** `--no-cache` (ignore and don't write), `md2site clean` (removes the cache and the output files listed in the manifest, refuses outside the output dir), `-v` prints "N pages re-rendered, M reused, K parsed". `watch` uses the same machinery (replacing the Prompt-22 ad-hoc incremental path) and keeps its ≤ 150 ms single-page budget.
7. **Budgets (audit machine, calibrated):** 1,000 pages / 1 body edit ≤ 0.4 s; 1,000 pages no change ≤ 0.25 s; 8,000 pages no change ≤ 1.5 s; cache size ≤ 3× the output size; **cold** build time must not regress (≤ 3 % overhead from cache writes; measure).

## Part B — `--jobs N|auto` (ship only if it pays)
8. `ProcessPoolExecutor` (spawn-safe; on Windows/macOS use `spawn`) parses and renders **cache-miss** pages in chunks; results merged in deterministic page order; shared read-only data (nav, alias table, anchor index) passed once per worker via initializer, never per task. Skip the pool below 200 cache-miss pages. Diagnostics merged and sorted exactly as single-process. Output must be byte-identical to `--jobs 1` (tree-hash test over the fixtures and 2,000-page `mixed_site`).
9. **Decision gate:** measure `--jobs 4` on 4,000 cold pages on a ≥ 4-core machine; ship only if ≥ **1.6×** faster and memory ≤ 2× single-process; otherwise keep the code behind a documented experimental flag or remove it, and record the numbers in `docs/decisions.md`. `jobs: 1` stays the default either way.

## Tests
- Unit: fingerprint inputs (each factor flips the fingerprint when changed), cache header mismatch handling, corruption injection (truncate/garble each file kind → full or partial rebuild, never crash), concurrent builds, `--no-cache`, `clean` safety, stat shortcut correctness (touch without change, change with same mtime, clock skew), include-dep invalidation, output-dir relocation.
- **The stateful equivalence test** (above) plus targeted regressions for each invalidation edge (title change → wikilink labels and nav in *other* pages; heading rename → fragment links elsewhere; new page → backlinks of targets; deleted page → broken-link diagnostics appear in linkers; alias added → redirect stub and link resolution; draft toggled).
- Stress: `warm_noop_1000`, `warm_edit_1000`, `warm_noop_8000`, `cold_overhead` cases with budgets; `jobs_equiv` and (if shipped) `jobs_speedup` cases; chaos: SIGKILL during cache write then rebuild → correct output.
- Watch: edit/delete/rename storms still end with output equal to a cold build (reuse Prompt-21 watch stress).

## Acceptance criteria
- [ ] Stateful equivalence test green (quick profile in CI; nightly 500 sequences clean).
- [ ] Warm budgets met with ≥ 20 % headroom; cold overhead ≤ 3 %.
- [ ] Cache corruption never crashes a build (tests prove each failure mode).
- [ ] `--jobs`: equivalence proven; speedup decision recorded (ship/flag/remove) with numbers.
- [ ] `ruff` + tests + stress quick + browser green; `md2site build docs --strict` clean.

## Out of scope
Distributed/remote caches, persisting Markdown token streams, cross-version cache migration (discard instead).

## Commit / handoff
`feat(cache): warm incremental builds`, `test(cache): stateful equivalence`, `feat(build): --jobs workers` (or `docs: jobs decision`) → push → report (budget table, equivalence run counts, jobs decision numbers).
