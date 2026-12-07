---
title: Stress Testing
order: 10
---

# Stress & Adversarial Testing

`md2site` includes an opt-in stress, fuzzing, server, watch, and real-world corpus test suite under `tests/stress/` so heavy runs stay out of default unit test execution (`pytest -q`).

## Quick start

Install optional test extras and run the quick stress profile (< 5 minutes):

```bash
pip install -e ".[dev,stress]"
pytest -m "stress and not browser" --stress-profile quick
```

Multiply timeout and runtime budgets on slower CI hosts using `STRESS_TIME_FACTOR`:

```bash
STRESS_TIME_FACTOR=2.0 pytest -m "stress and not browser" --stress-profile quick
```

See [the stress suite guide](../tests/stress/README.md) for profile details, `budgets.toml`, strict `known_issue` xfails, and `--update-baseline`.

## What is tested

| Layer | File(s) | Focus |
|---|---|---|
| **Scaling & RSS budgets** | `test_scaling.py`, `budgets.toml` | Subprocess wall time, peak RSS, deterministic tree hashing across 250–8,000 pages, log-log `O(n log n)` slope gates |
| **Hostile inputs & ReDoS** | `test_adversarial_inputs.py`, `test_redos.py` | 40+ pathological Markdown inputs, AST-audited regex inventory linearity |
| **Chaos & filesystem edges** | `test_chaos_concurrency.py`, `test_fs_edges.py` | Parallel writes, atomic `SIGKILL` recovery, NFC/NFD normalization, symlink & permission edges |
| **Hypothesis fuzzing** | `test_fuzz_properties.py`, `strategies.py` | 10 parser/linker/UI invariants (`ci` 200 examples, `nightly` 2,000 examples) + committed `regressions/` |
| **Dev server & watch storms** | `test_server_stress.py`, `test_watch_stress.py` | 200 concurrent GETs, 40+ path-traversal payloads, 500 SSE cycles, slowloris, 6 FS mutation storms over 500 pages |
| **Real-world corpora ratchet** | `test_realworld.py`, `corpora.toml` | Pinned OSS docs (`vuejs/docs`, `squidfunk/mkdocs-material`) checked for regressions & syntax leaks |
| **Browser & Accessibility (`file://`)** | `tests/browser/`, `test_browser_smoke.py` | Headless Chromium/Firefox/WebKit verification over `file://` (sharded search vs Python scorer parity, `<dialog>` lightbox, tabs, MathML layout, windowed nav, Mermaid, copy) + `axe-core` WCAG checks across 6 pages × 2 themes |

## Real-world corpora ratchet (`@pytest.mark.realworld`)

Pinned upstream repositories in `tests/stress/corpora.toml` are shallow-fetched on demand into `~/.cache/md2site-stress/<name>-<sha[:8]>`:

```bash
pytest -m realworld -v
```

Baselines (`pages`, diagnostic code counts, unrendered math %, and rendered-article syntax leaks) act as a **strict one-way ratchet**: counts may decrease as parser/linker support improves, but regressions fail the suite. Update baselines only intentionally via `--update-baseline`.

## Browser & Accessibility Suite (`@pytest.mark.browser`)

```bash
pip install -e ".[dev,stress,browser]"
python -m playwright install chromium
pytest -m browser -vv --browsers chromium
# Multi-engine (Chromium + Firefox + WebKit):
pytest -m browser -vv --browsers chromium,firefox,webkit
# Fast PR smoke subset:
pytest -m browser_smoke -vv
```

- **Local vs CI behavior:** When Playwright or browser binaries are absent locally, tests skip with setup instructions. In CI (`CI=true`), missing browsers fail immediately.
- **Traces on failure:** Every `@pytest.mark.browser` failure automatically retries once and saves Playwright `trace.zip` files to `test-results/browser-traces/`. Inspect any trace locally via:

```bash
python -m playwright show-trace test-results/browser-traces/<trace>.zip
```

- **Accessibility (`axe-core`):** Offline vendored `tests/vendor/axe.min.js` (test-only, never shipped in the wheel) audits six representative pages in light and dark mode plus mobile (`375px`), saving PNG screenshots and JSON reports to `test-results/browser-artifacts/`. Any genuine temporary exception must be registered in `tests/browser/axe_waivers.json` with `rule`, `page`, `rationale`, and an expiry release.
- **Flake quarantine:** Never silence flaky browser assertions with skips. Record repeatedly flaky node IDs (needing retry twice in a week) in `tests/browser/quarantine.txt` with owner, issue note, and date (`xfail` tracked visibly).

## GitHub Actions automation

- `.github/workflows/ci.yml` runs Python matrix tests plus `browser-smoke` (`-m browser_smoke` on Chromium).
- `.github/workflows/browser.yml` runs the full `pytest -m browser` + `axe-core` suite on Chromium for every push/PR and on `chromium`, `firefox`, and `webkit` nightly and via manual `workflow_dispatch`, uploading traces, screenshots, and axe JSON reports as artifacts.
- `.github/workflows/stress.yml` runs nightly at `03:17 UTC` (`full` profile on Ubuntu + `realworld` corpora), on manual `workflow_dispatch` (`quick` or `full`), and on pull requests carrying the `stress` label (plus cross-platform quick runs on macOS and Windows). `tests/stress/report.py` renders `stress-report.json` into a Markdown table for `$GITHUB_STEP_SUMMARY`.


### Warm Cache & Parallel Worker Cases (`test_cache_stress.py`, `test_cache_equivalence.py`)

- `warm_noop_1000` (`<= 0.25 s`) & `warm_edit_1000` (`<= 0.40 s`): 1,000-page no-op and single-body-edit incremental rebuild latency plus `.md2site-cache` size check (`<= 3x` output).
- `warm_noop_8000` (`<= 1.50 s`, `--stress-profile full`): 8,000-page no-op incremental rebuild.
- `cache_cold_1000`: cached cold build overhead vs `--no-cache` (`13.8–14.0%` total delta on 2 vCPU Xeon due to upfront source hashing & dependency fingerprints; `<= 25%` gate).
- `jobs_equiv_2000`: verifies byte-identical `tree_hash` across `--jobs 1`, `--jobs 2`, and `--jobs 4` on `mixed_site(2000)`.
- `WarmCacheEquivalenceMachine`: Hypothesis stateful sequence testing verifying warm incremental builds match cold builds across file edits, renames, deletes, includes, aliases, and config flips.
- `SIGKILL` mid-cache-write chaos recovery test proving clean rebuild after truncated/partial cache artifacts.
