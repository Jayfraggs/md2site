# Prompt 21 — Stress suite, part 2: fuzzing, server/watch stress, real-world corpora, browser smoke, nightly CI

**Goal:** finish the stress suite: property-based fuzzing that tries to violate md2site's invariants, abuse of the dev server and watcher, a pinned real-world corpus ratchet, an optional browser smoke test, and a scheduled CI job.
**Depends on:** 20. **Read first:** `AGENTS.md`, `00_V03_CONTEXT.md`, `PRD_v0.3_delta.md` §2, §9; `tests/stress/README.md` (from Prompt 20).
**Modules you own:** `tests/stress/**`, `.github/workflows/stress.yml`, `pyproject.toml` (`browser` extra).
**Time box:** ~3 h.

## Tasks
1. **Property-based tests (`test_fuzz_properties.py`, Hypothesis).**
   - Strategies in `tests/stress/strategies.py`: `markdown_text()` composes up to ~2 KB from fragments (headings with/without `{#id}`, every link form from PRD v1.2 §6.3 + clean links, wikilinks incl. malformed, fences with random info strings, tables, raw HTML, front matter valid/invalid, alerts, footnotes, task lists; **extend as syntaxes land**); `hrefs()` (unicode, `..`, `%xx`, backslashes, `?`, `#`, spaces, empty, very long); `filenames()`; `front_matter()`.
   - Properties (each its own test; run in-process through the library API, not the CLI, for speed):
     1. parse → resolve → render **never raises**;
     2. resolve is **idempotent** (second pass: no token changes, no new diagnostics);
     3. every emitted URL is relative, never starts with `/`, never ends with `/`, never contains `\`, no `javascript:`/`data:` survives as a live `href`;
     4. **no silent drops:** every local link in the source either maps to an existing output file *or* carries `class="broken-link"` and has a diagnostic;
     5. **escaping:** random strings in titles, headings, alt text, link text, filenames and front matter never produce a `<script>` element or an attribute breakout — parse the output with `html.parser` and assert only the known script tags exist;
     6. **determinism:** creating the same files in shuffled order yields an identical `tree_hash`;
     7. **ids:** all heading ids on a page are unique and every `#fragment` link resolves or is diagnosed;
     8. the front-matter parser never raises and returns either a dict or an error;
     9. the search-index payload is valid JS/JSON, contains no raw `</script`, and no U+2028/2029;
     10. `check` and `build` report the **same** diagnostics set.
   - Profiles: `ci` = 100 examples/property, `nightly` = 2,000, `quick` = 50. Print the Hypothesis seed on failure. Commit shrunk failing examples to `tests/stress/regressions/*.md` and replay them as plain `@example`s forever.
2. **Dev-server stress (`test_server_stress.py`).** Start `md2site watch` (or the server class directly) on port 0 against a built 300-page site:
   - 200 concurrent GETs (thread pool) → all 200 correct, p95 latency recorded;
   - **path-traversal corpus (≥ 40 encodings):** `/../`, `/%2e%2e/`, `/%2E%2E%2f`, `/..%5c`, `//etc/passwd`, `/%00`, `/.%2e/`, double-encoded `%252e%252e`, backslashes, `/assets/../../x`, absolute Windows paths, an in-site symlink pointing outside — every one returns 400/403/404 and never outside content;
   - 500 SSE connect/disconnect cycles → open-fd count (Linux: `/proc/self/fd`; elsewhere `psutil`) returns to baseline ±5; no thread leak;
   - 64 KB header, 10k headers, malformed request lines, `POST`/`PUT`/`OPTIONS` → 4xx/501, server still alive;
   - slow partial requests do not block other clients; SIGINT/`KeyboardInterrupt` shuts down in ≤ 3 s.
3. **Watch stress (`test_watch_stress.py`, POSIX-first).** `watch` over a 500-page tree in a subprocess; apply storms: touch all files; rename a directory; delete + recreate; create 200 files in 1 s; edit the config; replace a file with a directory. After quiescence (≤ 5 s) assert: server still responds; served tree hash == a fresh `build` hash; ≥ 1 SSE `reload` delivered; RSS after 10 storm cycles ≤ 1.5× RSS after the first; fd count stable; clean shutdown.
4. **Real-world corpora (`test_realworld.py`, marker `realworld`).**
   - `tests/stress/corpora.toml` pins corpora (URL, **commit SHA**, docs subdir). Start with `vuejs/docs` @ `f66b5825d64a722ea6abc6eaae9974aa09c0c109` (`src`) and `squidfunk/mkdocs-material` @ `bcc3f28764178139b4cee96b9fb0c2ccd9bf2bd2` (`docs`).
   - Fetch: `git init` → `git remote add origin URL` → `git fetch --depth 1 origin <sha>` → `git checkout FETCH_HEAD`, cached under `~/.cache/md2site-stress/<name>-<sha[:8]>`; offline or fetch failure → `pytest.skip` with the reason (never fail on network).
   - Per corpus assert: no traceback; `build` rc 0; `check --json` parses; **site crawler** (Prompt 09) passes on the output for every internal reference that md2site claims to have resolved; time within budget.
   - **Ratchet:** `[corpus.<name>.baseline]` stores total warnings, counts per code, and `syntax_leak` (see below). Tests fail if any number **rises**. `--update-baseline` rewrites the file; the agent must **never raise a number** — if it is tempted, stop and report.
   - **`syntax_leak` oracle:** strip tags from rendered article text outside `<pre>/<code>` and count lines that start with `!!! `, `??? `, `???+ `, `=== "`, `::: `, or that contain literal `{#…}` on a heading, or `[TOC]`. Record per corpus. Today `mkdocs-material` will have a large number; Prompts 23–25 must ratchet it down to 0. Also report the share of pages containing unrendered `$…$` math.
   - Record initial baselines **now** (post-Prompt 19 behaviour) and commit them.
5. **Browser smoke (`test_browser_smoke.py`, marker `browser`, optional extra `browser = ["playwright"]`).** Build a 1,000-page mixed site; with Playwright Chromium (Firefox/WebKit if installed) open pages via `file://`:
   - zero console errors; every network request is `file:`; no external hosts;
   - Ctrl/Cmd+K search opens, first query returns results within the budget (record time-to-first-result and index load time);
   - deep page (depth ≥ 3) loads CSS/nav correctly; theme set before first paint (capture `data-theme` in an init script at `DOMContentLoaded`); mobile viewport 375 px has `scrollWidth <= innerWidth`;
   - Mermaid page renders an `<svg>`; (math/tabs assertions are added in Prompts 24–25).
   Provide `tests/stress/browser_README.md` with install steps; skip cleanly if Playwright or browsers are missing.
6. **Report and CI.**
   - `report.py`: merge `stress-report.json` files into a Markdown table written to `$GITHUB_STEP_SUMMARY` and to `stress-report.md`.
   - `.github/workflows/stress.yml`: triggers = nightly cron (e.g. 03:17 UTC), `workflow_dispatch` (input `profile: quick|full`), and PRs labelled `stress`. Ubuntu runs `full` on schedule; macOS + Windows run `quick` filesystem-edge tests only. Env `STRESS_TIME_FACTOR=2`. Job timeout 45 min. Upload `stress-report.json/.md` and a zip of failing corpus *seeds* (not outputs). Cache the real-world corpora. Pin action major versions (check current majors).
7. **Docs:** `docs/stress-testing.md` (what each part protects, how to run, how to read a report, how budgets/ratchets work) and add it to the docs nav.

## Acceptance criteria
- [ ] `pytest -m "stress and not browser" --stress-profile quick` is green (known issues remain strict xfails) in < 5 min.
- [ ] Each of the 10 properties runs ≥ 2,000 examples under the `nightly` profile at least once locally; any real bug found is fixed with a regression test (or filed in `docs/TODO.md` with a minimal repro if it belongs to a later prompt) — **list every finding in the report**.
- [ ] The traversal corpus has zero 200 responses for outside paths; fd/thread counts stable.
- [ ] Real-world baselines committed; the ratchet test fails if you artificially raise a count (verify, then revert).
- [ ] The browser test passes locally on Chromium (or is cleanly skipped with a clear message).
- [ ] `stress.yml` validated (use `act` or a dry-run/lint if available; otherwise run it via `workflow_dispatch` and paste the run URL).
- [ ] `ruff` + default tests green; `md2site build docs --strict` clean.

## Out of scope
Performance fixes (Prompt 22). New product features.

## Commit / handoff
`test(stress): hypothesis properties`, `test(stress): server and watch`, `test(stress): real-world ratchet`, `ci: stress workflow` → push → report (findings list; baselines recorded; CI run URL).
