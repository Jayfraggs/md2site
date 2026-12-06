# md2site Stress & Adversarial Suite

This directory contains opt-in scaling, adversarial-input, regex-linearity, chaos/concurrency, and filesystem edge tests. Every build runs in an isolated subprocess under hard timeouts with peak RSS monitoring (`psutil`, falling back to POSIX `resource`).

Default `pytest` runs exclude `@pytest.mark.stress`, `@pytest.mark.realworld`, and `@pytest.mark.browser` via `addopts` in `pyproject.toml`.

## Installation & Profiles

Install optional stress dependencies:

```bash
pip install -e ".[dev,stress]"
```

Run the quick stress profile (< 3 min, scales up to 2,000 pages):

```bash
pytest -m stress --stress-profile quick
```

Run the full stress profile (scales up to 8,000 pages):

```bash
pytest -m stress --stress-profile full
```

Multiply time budgets on slower CI hosts using `STRESS_TIME_FACTOR`:

```bash
STRESS_TIME_FACTOR=2.0 pytest -m stress --stress-profile quick
```

## Budgets, Known Issues & Baselines

- **Budgets live in `tests/stress/budgets.toml`** (`max_secs`, `max_rss_mb`, `max_out_mb`, `max_avg_kb`, plus slope bounds under `[scale_slope]`).
- **Known issues (`known_issue = "22"`)** act as strict xfails: breaching the budget records `XFAIL`, while passing within budget fails loudly (`XPASS`) so solved bottlenecks force removal of the `known_issue` marker.
- **Reports & baselines:** every stress run writes `tests/stress/stress-report.json` (gitignored) and prints a summary table. Run with `--update-baseline` to update `tests/stress/baseline.json` and print diffs. Non-xfail regressions exceeding +25% time (with delta > 0.2 s) or +30% RSS (with delta > 20 MB) fail `test_z_baseline.py`.

## Reproducing Failures

Corpora are generated deterministically from fixed seeds (`seed = 42` in `corpus.py`, `rng` seeds printed on chaos failures). To inspect a generated corpus, invoke `corpus.py` helpers into a scratch folder and run:

```bash
python -m md2site build /path/to/corpus --out /tmp/out
```

## Adding New Cases

1. Add a generator or `AdversarialCase` in `tests/stress/adversarial.py` or `corpus.py`.
2. Add a budget table `[case_key]` in `tests/stress/budgets.toml`.
3. If adding a new `re.*` call in `src/md2site/`, register an adversarial ReDoS input in `REGISTERED_REGEX_TESTS` inside `tests/stress/test_redos.py` (CI fails if any regex is left unregistered).
