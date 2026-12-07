# Prompt 37 — Flat-directory pagination and stress-budget headroom

**Goal:** (1) fix the only unbounded page left in v0.3 — a directory with 10,000+ pages produced a **437 KB** root `index.html` — and (2) restore **≥ 20 % headroom** on every full-profile stress case by optimizing the hot spots *and* making budgets machine-calibrated, so CI is not a coin flip. (Your v0.4 items 1 and 3.)
**Depends on:** 31–34. **Read first:** `AGENTS.md`, `00_V04_CONTEXT.md` (rules 2–3), `PRD_v0.4_delta.md` §3 (`dir_index_page_size`), §7; `docs/AUDIT-0.3.md` §2.2 and §4; `tests/stress/budgets.toml`, `baseline.json`, `harness.py`.
**Modules you own:** `nav.py`, `render.py`, `templates/partials/*`, `static/js/nav-tree.js`, `build.py`, `links.py`/`diagnostics.py`/`cli.py` (hot paths only), `tests/stress/calibrate.py` (new), `budgets.toml`, `conftest.py`, `.github/workflows/stress.yml`.
**Time box:** ~4 h.

## Part A — pagination
1. **Synthetic directory indexes paginate.** A directory index (synthetic, or the generated children listing under a real `index.md`) with more than `dir_index_page_size` (default 200) entries splits into `index.html`, `index-page-2.html`, … Each page lists ≤ 200 entries and carries `<nav aria-label="Pagination">` (first/prev/numbered window/next/last, `aria-current="page"`); for > 1,000 entries add an A–Z jump bar (first-letter anchors → the right page). Entries sorted by nav order; deterministic; pages flagged `synthetic` (excluded from sitemap/llms/search/graph).
2. **Root `index.md` with a flat listing:** keep the author's page intact; the generated "pages in this section" block shows the first N entries plus a link to the paginated listing. No generated or authored page may exceed **100 KB** for the 10,000-page flat case (assert largest HTML file).
3. **Sidebar sibling chunking:** the windowed sibling list (±25 around the current page) links "… N more" to the **correct pagination page** for that page's position; "show all" in JS pages through `nav-data.js` in chunks of 200 (no 10,000-node DOM at once; use `DocumentFragment` batches / `requestIdleCallback`). Keyboard operable; works from `file://`; no-JS path = pagination pages.
4. **Budgets:** 10,000 flat pages build ≤ 20 s (audit measured 19.27 s), largest page ≤ 100 KB, average page ≤ 20 KB.

## Part B — headroom and calibrated budgets
5. **Profile first**, report the top-10 hotspots (cumulative and self time) for `diag_flood_100k` (20.87 s), `links10k_tree3k` (9.34 s), `scale_1000/2000/4000/8000`, `links250k_500pages` (32 s). Fix in descending order; commit each fix with the measured delta. Likely wins: avoid per-diagnostic dataclass churn and repeated `str.format` in the collector; stream human output; precompute `(file → lines)` tables once; replace per-link `os.path`/`PurePosixPath` construction with cached string ops; batch Jinja context creation; bytes-based emit hashing; reduce `difflib` shortlist re-ranking. **Never** weaken a budget to get headroom.
6. **Calibration (`tests/stress/calibrate.py`):** a fixed micro-benchmark (e.g. 2 s of: string splitting, dict updates, `hashlib.sha256` of 1 MB buffers, `json.dumps/loads` of a fixed structure, small file writes) executed once per session in the harness process; `machine_factor = measured / reference_seconds` where `reference_seconds` is recorded on the audit machine (store it in `budgets.toml` header with the machine description). Budgets are expressed in **reference seconds**; the harness multiplies by `machine_factor` (clamped to [0.5, 4]) *instead of* the blunt `STRESS_TIME_FACTOR=2`. Print `machine_factor` and the effective budgets at the top of every report; record the factor in `stress-report.json`.
7. **Headroom gate:** a new test fails when `measured > 0.8 × effective_budget` for any non-xfail full-profile case on a machine with `0.8 ≤ machine_factor ≤ 1.25` (i.e. near the reference). Elsewhere it only warns. Re-baseline `baseline.json` after the optimizations (downward only).
8. **Variance detection:** the nightly workflow runs each full case **3×** and uses the median; a case whose spread (max−min)/median exceeds 15 % is flagged in the report and quarantined from the headroom gate until investigated (file in `tests/stress/quarantine.txt` with a reason).
9. **Targets (audit machine):** `diag_flood_100k` ≤ 17 s, `links10k_tree3k` ≤ 8 s, `scale_1000` ≤ 2.0 s, `scale_8000` ≤ 13.5 s; all others ≥ 20 % headroom. If a target proves impossible, record profile + reasoning in `docs/decisions.md` and keep the case honest (do not loosen silently).
10. **Docs:** `docs/stress-testing.md` (calibration, headroom rule, variance policy), `docs/architecture.md` (pagination), `docs/configuration.md`, `CHANGELOG.md`.

## Tests
- Pagination: exact page boundaries (199/200/201/400/401 entries), jump bar, prev/next at both ends, `aria-current`, deterministic bytes, synthetic exclusions, reachability crawl without JS for 10,000 pages, link correctness of "… N more" for first/middle/last positions, interaction with imported nav (Prompt 36) and `link_style`.
- Browser (Prompt 30 suite): "show all" chunked rendering keeps frame time sane (no long task > 200 ms), keyboard operation.
- Stress: add `flat_10000` (largest-page and total-size assertions), `flat_10000_root_index`, `pagination_jump_bar`; Hypothesis property: for any N in [0, 5,000] and page size P, every entry appears in exactly one pagination page and links resolve.
- Calibration: unit-test the factor clamp and the budget multiplication; a test that proves the headroom gate fires (inject a sleep in a scratch branch; verify; revert).
- Headroom report: paste the before/after table for **every** full-profile case with effective budget and headroom %.

## Acceptance criteria
- [ ] 10,000-page flat directory: largest page ≤ 100 KB, build ≤ 20 s, every page reachable without JS.
- [ ] Every full-profile case ≤ 0.8 × effective budget on the audit machine (table in report).
- [ ] Budgets are calibrated; no budget increased (diff of `budgets.toml` shown, any decrease noted).
- [ ] Nightly workflow runs 3× medians and reports variance.
- [ ] `ruff` + tests + stress quick + browser green; `md2site build docs --strict` clean.

## Out of scope
Parallelism and warm caches (38), search changes (40).

## Commit / handoff
`feat(nav): paginated synthetic directory indexes`, `perf: <hotspot> (measured Δ)` × N, `test(stress): calibrated budgets and headroom gate`, `ci: nightly medians and variance report` → push → report (headroom table, profiles, decisions).
