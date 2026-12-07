# Prompt 30 — Browser smoke in CI and automated accessibility

**Goal:** the v0.3 audit's top risk #3 was that no real browser ever exercised search shards, the `<dialog>` lightbox, tabs, KaTeX layout or windowed navigation. Run them headless in CI on every push, add axe-core accessibility checks, and fix whatever breaks.
**Depends on:** v0.3 `main`. **Read first:** `AGENTS.md`, `00_V04_CONTEXT.md`, `PRD_v0.4_delta.md` §6 (row 30), §9.3; `tests/stress/test_browser_smoke.py`, `tests/stress/browser_README.md`.
**Modules you own:** `tests/stress/test_browser_smoke.py` (split into `tests/browser/` if it grows), `tests/vendor/axe.min.js` (+ license), `.github/workflows/browser.yml`, `.github/workflows/ci.yml` (small smoke job), `pyproject.toml` (`browser` extra), and any product bug you must fix to turn tests green.
**Time box:** ~3.5 h.

## Tasks
1. **Fixture sites (built once per session, cached):** (a) repo `docs/`; (b) `tests/fixtures/mkdocs_syntax` with a `site_url`; (c) a generated **mixed 1,000-page site** whose search index exceeds `search.shard_threshold_bytes` (assert the shard files exist — otherwise the test is meaningless); (d) a **windowed-nav site** (≥ 400 pages, one flat 300-page directory); (e) the math corpus page; (f) a page with tabs, lightbox images, Mermaid, code blocks, callouts, backlinks.
2. **Playwright harness (`browser` extra = `playwright`):** pytest fixtures launching Chromium (Firefox/WebKit when `--browsers` says so), `file://` URLs only, a request log (`page.on("request")`), a console log (`page.on("console")`, `pageerror`), tracing on failure (`trace.zip` uploaded by CI). Skip with a precise message if browsers are missing locally; **never skip in CI**.
3. **Behaviours to assert (each its own test; Chromium required, Firefox+WebKit in the nightly matrix):**
   - **Global:** zero console errors/warnings from md2site code; every request is `file:`; no external hosts; no layout shift beyond the page's own images; `data-theme` is set before first paint (capture in an init script at `DOMContentLoaded`); reload in dark mode shows no white flash (sample `getComputedStyle(body).backgroundColor` at the earliest paint hook).
   - **Sharded search on `file://`:** open with Ctrl/Cmd+K and the header button; meta results appear before bodies finish loading; after all shards load, ≥ 20 queries return the same top-5 as a **Python reference scorer** (write `tests/search_ref.py` mirroring the documented scoring; the JS and the reference must agree — fix whichever is wrong and say which in the report); keyboard ↑/↓/Enter/Esc; focus trap and focus restore; the dialog has the right roles/labels; shard-load failure shows the visible error state (simulate by blocking one shard).
   - **`<dialog>` lightbox:** click opens, Esc closes, backdrop click closes, focus returns to the image, Tab stays inside, caption equals alt text, images inside links do not open it, `.no-lightbox` is respected, keyboard (Enter on a focused image) works.
   - **Tabs:** roving tabindex, ←/→/Home/End, `aria-selected` sync, selection sync across groups with the same label set, persistence across reload (`localStorage["md2site-tabs"]`), no-JS fallback (JavaScript disabled context shows all panels with labels), print emulation shows all panels.
   - **KaTeX/MathML layout:** every `.math` becomes a `<math>` element; inline math has non-zero bounding boxes and sits on the text baseline within a tolerance; display math is horizontally centred and, when wider than the viewport, scrolls inside its own container without causing page-level horizontal scroll; computed text colour in dark mode contrasts with the background (≥ 4.5:1); zero console errors.
   - **Windowed navigation:** only ancestors expanded; expanding a collapsed directory loads `nav-data.js` once and renders children; "show all" in the 300-page flat directory works; keyboard operable; current page highlighted; every page reachable with JS disabled via sidebar + synthetic indexes.
   - **Theme/responsive/print:** toggle persists; 375 px viewport has `scrollWidth <= innerWidth` and a working drawer; print emulation hides chrome.
   - **Mermaid:** SVG renders and re-renders on theme change.
   - **Copy button:** clipboard text excludes line numbers (grant clipboard permissions in Chromium; use the `execCommand` fallback path under Firefox/WebKit).
4. **Accessibility with axe-core (test-only):** vendor a pinned `axe.min.js` (≥ 14 days old, MPL-2.0 license text alongside) under `tests/vendor/` — **not** in the wheel. Run it on six pages (home, deep page, search dialog open, page with tabs+callouts, math page, 404) × light and dark (and mobile viewport for two of them). **Fail on serious/critical violations.** Genuine waivers live in `tests/browser/axe_waivers.json` with a rationale and an expiry release; fix real issues in templates/CSS (expect candidates: dialog labelling, colour contrast in a callout variant, link purpose in backlinks, `aria-current`, heading order).
5. **CI (`.github/workflows/browser.yml`):** triggers = push to `main`, pull requests, nightly cron, manual. Matrix: `chromium` on every trigger; `firefox` and `webkit` on nightly/manual. Steps: checkout, setup-python, `pip install -e ".[dev,stress,browser]"`, `python -m playwright install --with-deps <browser>`, build fixture sites, `pytest -m browser`. Upload traces, screenshots of the six axe pages (light+dark), and the axe JSON report as artifacts. Pin action major versions (check current majors). Add a **fast subset** (global + search + tabs, Chromium) to `ci.yml` so pull requests get feedback in minutes.
6. **Flake policy:** one automatic retry with trace; a test that needs the retry twice in a week is quarantined via `tests/browser/quarantine.txt` with an owner and issue note — never silently skipped.
7. **Docs:** extend `docs/stress-testing.md` (how to run browser tests locally, how to read a trace, how to add a waiver) and the README testing section.

## Acceptance criteria
- [ ] `pytest -m browser` green locally on Chromium; the CI workflow green on push (paste the run URL) with Firefox + WebKit green on a manual dispatch.
- [ ] The sharded-search test proves shards were actually used (asserts the shard files and ≥ 2 body shards loaded).
- [ ] axe: zero serious/critical on all six pages in both themes; waivers (if any) justified.
- [ ] Every product bug found is fixed with a regression test **or** logged in `docs/TODO.md` with a minimal repro — list them all in the report (this is the main evidence the suite has teeth).
- [ ] `ruff` + default tests green; no new runtime dependency; `md2site build docs --strict` clean.

## Out of scope
Pixel-diff visual regression (COULD, skip unless trivial), cross-OS browser runs, performance budgets for search latency (Prompt 40).

## Commit / handoff
`test(browser): playwright suite`, `test(a11y): axe-core checks`, `ci: browser workflow`, plus `fix:` commits for bugs found → push → report (run URLs, bug list, axe summary, artifact names).
