# Project State Snapshot

- **Date:** 2026-12-20
- **Package version in `src/md2site/__init__.py`:** `0.5.0` (final-pack Prompts 55–60 complete; release audit/bump in Prompt 61)
- **Runtime dependencies (exact 5):** `markdown-it-py>=3,<5`, `mdit-py-plugins>=0.4,<1`, `pygments>=2.17,<3`, `jinja2>=3.1,<4`, `watchdog>=4,<7`
- **Public Python API:** `md2site.__all__ = ["__version__", "main"]`
- **Docs pages:** 42+ pages, building strictly with `0 errors, 0 warnings`
- **Markup contract goldens:** `tests/contracts/` (29 stable component HTML goldens + `contracts.lock`)
- **Schemas:** `docs/schema/` (`config.schema.json`, `check-output.schema.json`, `components-output.schema.json`, `doctor-output.schema.json`) + `.snapshots/`

## Test Inventory

| Suite | Command | Typical Runtime |
|---|---|---|
| Default unit & fixture suite | `.venv/bin/pytest -q` | ~20–40 s |
| Prompt 60 stabilization/contract suite | `.venv/bin/pytest tests/test_stability_and_contracts.py -q` | < 3 s |
| Lint & format | `.venv/bin/ruff check src tests && .venv/bin/ruff format --check src tests` | ~1 s |
| Dogfood strict docs build | `.venv/bin/md2site build docs --out /tmp/md2site-docs-check --strict` | ~1.2 s |
| Stress (ReDoS + widgets) | `.venv/bin/pytest -m stress tests/stress/test_redos.py tests/stress/test_widgets_stress.py -q` | ~3 s |
| Browser isolation (CI / Playwright) | `.venv/bin/pytest -m browser tests/browser/test_widget_isolation.py` | requires Playwright |

## Pinned Assets

See `THIRD_PARTY_LICENSES.md` for version, source URL, SHA-256, and vendored date for Mermaid and KaTeX.

## Known Limitations

- Playwright `-m browser` tests and `hypothesis` property tests require optional extras (`pip install -e ".[browser,stress]"`) not installed in minimal dev environments.
- With site-level `csp: true`, sandboxed widgets are intentionally disabled (`MD2S030`) until three-engine `srcdoc` CSP hash inheritance is verified.
- Windows stress timings are sensitive to runner CPU variance; see `.github/workflows/`.

## Open Risks (Top 5)

1. `srcdoc` CSP hash inheritance differences across Chromium/Firefox/WebKit (mitigated by disabling widgets when `csp: true`).
2. Per-iframe CPU/memory exhaustion inside widget frames (mitigated by `loading="lazy"` and Reload control).
3. Giant flat directories producing large `index.html` fallback lists (tracked in [Roadmap](roadmap.md)).
4. Vendored Mermaid/KaTeX major-version upgrades changing DOM/CSS hooks (mitigated by manifest & contract tests).
5. Upstream major releases of the five runtime dependencies (bounded via `<major` upper bounds in `pyproject.toml`).

## 10-Minute Verification

```bash
.venv/bin/ruff check src tests && .venv/bin/ruff format --check src tests
.venv/bin/pytest -q
.venv/bin/pytest -m stress tests/stress/test_redos.py tests/stress/test_widgets_stress.py -q
.venv/bin/md2site build docs --out /tmp/md2site-docs-check --strict
rm -rf /tmp/md2site-docs-check
```
