## Summary

- What changed and why?

## Checklist

- [ ] `ruff check src tests` and `ruff format --check src tests` pass
- [ ] `pytest -q` passes
- [ ] `md2site build docs --out /tmp/pr-docs --strict` passes (0 errors, 0 warnings)
- [ ] Contract goldens (`tests/contracts/`) updated + `CHANGELOG.md` entry added if stable markup changed
- [ ] `docs/schema/config.schema.json` / `docs/stability.md` updated if config or public surface changed
