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
| **Browser smoke (`file://`)** | `test_browser_smoke.py` | Optional Chromium checks for `Ctrl+K` search, Mermaid `<svg>`, depth >= 3 assets, theme persistence, 375 px overflow |

## Real-world corpora ratchet (`@pytest.mark.realworld`)

Pinned upstream repositories in `tests/stress/corpora.toml` are shallow-fetched on demand into `~/.cache/md2site-stress/<name>-<sha[:8]>`:

```bash
pytest -m realworld -v
```

Baselines (`pages`, diagnostic code counts, unrendered math %, and rendered-article syntax leaks) act as a **strict one-way ratchet**: counts may decrease as parser/linker support improves, but regressions fail the suite. Update baselines only intentionally via `--update-baseline`.

## Optional browser smoke (`@pytest.mark.browser`)

```bash
pip install -e ".[dev,stress,browser]"
python -m playwright install chromium
pytest -m browser -v
```

See [the browser test guide](../tests/stress/browser_README.md) for details. When Playwright or Chromium is absent, `pytest -m browser` skips cleanly.

## GitHub Actions automation

`.github/workflows/stress.yml` runs nightly at `03:17 UTC` (`full` profile on Ubuntu + `realworld` corpora), on manual `workflow_dispatch` (`quick` or `full`), and on pull requests carrying the `stress` label (plus cross-platform quick runs on macOS and Windows). `tests/stress/report.py` renders `stress-report.json` into a Markdown table for `$GITHUB_STEP_SUMMARY`.
