# Contributing to md2site

Thank you for contributing! `md2site` is **feature-complete and in maintenance mode**: bug fixes, security fixes, Python/browser/dependency compatibility updates, vendored asset updates, and documentation improvements are welcome. New syntax, config keys, or components should be discussed in an issue first.

## Quick Verification (< 10 minutes)

```bash
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check src tests
.venv/bin/ruff format --check src tests
.venv/bin/pytest -q
.venv/bin/md2site build docs --out /tmp/md2site-docs-check --strict
```

Optional suites:
- Stress / ReDoS: `.venv/bin/pytest -m stress tests/stress/test_redos.py tests/stress/test_widgets_stress.py -q`
- Browser isolation (requires `pip install -e ".[browser]"` + Playwright browsers): `.venv/bin/pytest -m browser tests/browser/test_widget_isolation.py`

## Commit Style & Rules

- Use Conventional Commits (`feat:`, `fix:`, `test:`, `docs:`, `chore:`, `ci:`).
- Never commit `_site/`, `.venv/`, or build artifacts.
- Keep the five runtime dependencies minimal (no new runtime deps without a decision entry in `docs/decisions.md`).
- Changes to stable component markup require updating `tests/contracts/` and recording the component name under `### Contract changes` in `CHANGELOG.md`.
- Changes to `config.py` defaults require regenerating `docs/schema/config.schema.json`.
- Changes to `diagnostics_catalog.py` or `components.py` require regenerating `docs/diagnostics.md` / `docs/components.md`.
