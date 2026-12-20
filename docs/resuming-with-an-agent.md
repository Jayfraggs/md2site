# Resuming With an Agent

Use this page when opening a fresh session (human or AI agent) to maintain `md2site`.

## Read First

1. `AGENTS.md` — standing rules, data model, pipeline stages.
2. [STATE.md](STATE.md) — current version, test commands, limitations, risks.
3. [maintaining.md](maintaining.md) — architecture map, routine chores, checklists.
4. [stability.md](stability.md) — what is frozen vs experimental.
5. `docs/decisions.md` — rationale behind past design choices.

## Ready-to-Use Opening Prompts

### (a) Bug Fix
> Read `AGENTS.md`, `docs/STATE.md`, and `docs/maintaining.md`. Fix `<bug description>` with the smallest change that respects `file://`, zero runtime network, and determinism. Add a regression test, verify `ruff check src tests`, `ruff format --check src tests`, `pytest -q`, and `md2site build docs --out /tmp/check --strict`, then commit with `fix: ...` and push.

### (b) Dependency / Browser Compatibility Update
> Read `AGENTS.md`, `docs/STATE.md`, and `THIRD_PARTY_LICENSES.md`. Update `<dependency or vendored asset>` within compatibility policy, verify all contract goldens (`tests/contracts/`), `tests/test_stability_and_contracts.py`, and `md2site build docs --out /tmp/check --strict`. Report any SHA-256 or markup changes.

### (c) Security Report
> Read `SECURITY.md`, `docs/threat-model.md`, and `docs/security.md`. Reproduce `<report>`, fix the root cause without weakening sandbox/CSP/escaping guarantees, add a regression test (and adversarial case in `tests/browser/test_widget_isolation.py` if widget-related), and verify all tests and strict docs build.

## What "Done" Means

- `ruff check src tests` and `ruff format --check src tests` pass.
- Relevant `pytest` suites (including `tests/test_stability_and_contracts.py`) pass.
- `md2site build docs --out /tmp/check --strict` produces 0 errors and 0 warnings.
- Conventional Commit pushed cleanly (never commit `_site/`, `.venv/`, or build artifacts).
