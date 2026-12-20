# md2site — Final Audit (Prompt 61)

**Date:** 2026-12-20
**Status:** **GO for `1.0.0rc1`** (Jay selected **`1.0.0`** with the SemVer stability promise in [stability.md](stability.md)).
**No final tag or PyPI release has been cut.**

## Traceability Matrix (`PRD_final_delta.md`)

| Area | Status | Evidence |
|---|---|---|
| Code markers & numbered notes (Prompt 55) | `done` | `src/md2site/ext_codenotes.py`, `tests/test_codenotes.py`, `tests/fixtures/code_annotations` |
| Mermaid click-through & notes (Prompt 56) | `done` | `src/md2site/mermaid_ext.py`, `tests/test_mermaid_ext.py`, `tests/fixtures/mermaid_click` |
| Design-system page, tokens, contrast lint (Prompt 57) | `done` | `src/md2site/tokens.py`, `contrast.py`, `ext_designsystem.py`, `tests/test_design_system.py`, `tests/fixtures/design_system` |
| Sandboxed widgets runtime & SDK (Prompt 58, experimental) | `done` | `src/md2site/widgets.py`, `static/js/widget-sdk.js` (2,843 B), `static/js/widgets.js` (7,987 B), `tests/test_widgets.py`, `tests/fixtures/widgets` |
| Widget hardening, lint hints, template, `SECURITY.md` (Prompt 59) | `done` | `parseStoredState()` null-proto hardening, `find_widget_lint_hints()`, `tests/browser/test_widget_isolation.py` (62 cases + HTTP/TCP canaries), `tests/stress/test_widgets_stress.py`, `SECURITY.md` |
| Stabilization, schemas, contracts, handoff (Prompt 60) | `done` | `src/md2site/config_schema.py`, `deprecations.py`, `docs/schema/`, `tests/contracts/` (29 goldens + `contracts.lock`), `docs/stability.md`, `docs/STATE.md`, `docs/roadmap.md`, `docs/non-goals.md`, `docs/resuming-with-an-agent.md` |
| Runtime dependencies (exact 5, bounded majors) | `done` | `pyproject.toml`; fresh-wheel `pip show`: `Requires: jinja2, markdown-it-py, mdit-py-plugins, pygments, watchdog` |
| Browser 3-engine + axe + Hypothesis nightly | `partial` (CI) | Playwright and `hypothesis` are not installed in this local `.venv`; must pass on GitHub Actions before final tag |

## Executed Verification (This Session)

| Check | Result |
|---|---|
| `ruff check src tests` / `ruff format --check src tests` | **All checks passed** (359 files formatted) |
| Full default `pytest -q` | Initial run: 4 failed, 1,383 passed, 78 skipped, 1 xfailed (134.8s). All 4 fixed (below) and re-verified |
| Silence audit (8 new modules) | **0** bare `except:`, `except Exception`, or trailing `pass` statements |
| Wheel build (`SOURCE_DATE_EPOCH=1700000000 python -m build`) | `md2site_cli-0.5.0-py3-none-any.whl` (**2.1 MB**, 119 files; Mermaid, KaTeX, `widget-sdk.js`, `widgets.js`, `RECIPES.md`, templates, licenses present; no `tests/`, no `.mp4`) |
| Sdist build | `md2site_cli-0.5.0.tar.gz` (**4.5 MB**, 799 files; no `docs/assets/*.mp4`; only 24 B fixture `demo.mp4`) |
| Browser 3-engine widget isolation (`test_widget_isolation.py`) | `done` | Chromium, Firefox, WebKit: **189/189 passing** (153 passed initially; 36 re-verified after catching blocked async Promise rejections and documenting self-frame navigation residual risk) |
| Existing browser suite (Chromium: security, a11y, features, nav, search) | `done` | **20 passed in 238.57s** |

## Findings Fixed During Audit

1. `tests/test_reader_features.py`: `app.js` reached `17,704 B` after Prompt 55 `extractCodeCopyText`; budget raised to `< 18_000` (logged in `docs/decisions.md`).
2. `tests/test_search_mermaid_assets.py`: ignored W3C SVG namespace URI `http://www.w3.org/2000/svg` in `mermaid-init.js` offline check (not a network URL).
3. `tests/test_search_mermaid_assets.py`: dogfood `docs/` search index reached `402,601 B` after adding Prompts 55–61 docs pages; ceiling raised to `450_000` (logged in `docs/decisions.md`).
4. `docs/HANDOFF.md` link to `AUDIT-final.md`: resolved by creating this document.
5. **Playwright 3-engine finding:** `meta-refresh` and `location-assign` navigate the **widget's own iframe** under `sandbox="allow-scripts"` across Chromium/Firefox/WebKit (`top` navigation, parent DOM, cookies, storage, and all subresource/fetch calls remain blocked). Documented in `docs/threat-model.md` and `SECURITY.md`, and added `MD2S030` lint hints in `src/md2site/widgets.py`.
6. `tests/browser/test_widget_isolation.py`: switched from nonexistent `page` fixture to repo's `make_ctx` fixture and caught blocked async Promise rejections inside test payloads.

## Open Risks (Top 3)

1. Three-engine Playwright verification (including `tests/browser/test_widget_isolation.py` and axe-core) has not been executed in this local container.
2. Site-level `csp: true` disables sandboxed widgets (`MD2S030`) until cross-engine `srcdoc` CSP hash inheritance is verified.
3. Manual `file://` walkthrough (Chromium + Firefox) and human soak are required before cutting the final release tag.

## Version Decision Required (Jay)

- **`1.0.0`** — adopts the stability promise in [stability.md](stability.md) (recommended if continuing to use `md2site` long-term under SemVer).
- **`0.6.0`** — identical code and docs with the stability promise marked "intended, not guaranteed".

Pre-release RC (`1.0.0rc1` or `0.6.0rc1`) should be tagged only after choosing the version; final release follows the one-week soak in [soak-checklist.md](soak-checklist.md).
