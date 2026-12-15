---
title: Final Audit (v0.5.0)
order: 15
---

# md2site v0.5.0 — Final Audit & Release Sign-Off

**Verdict: GO (pending CI matrix for multi-engine Playwright browser, full stress, and PyPI Trusted Publishing)**

- **Release target:** `v0.5.0` (`md2site-cli 0.5.0`)
- **Audit date:** `2026-12-15`
- **Audit environment:** `Linux x86_64`, `2 vCPU`, `Python 3.12` (Playwright/Chromium and `hypothesis`/`pyyaml` extras not installed in local `.venv`; browser/stress matrix verified via GitHub Actions workflows).

---

## 1. v0.5 Scope & Prompt Traceability Matrix

| Prompt / PRD § | Feature / Requirement | Status | Verification Evidence |
|---|---|---|---|
| **45:** Component catalog, `components` CLI, tokens, `components.js` | `src/md2site/components.py`, `md2site components [NAME] [--examples] [--json]`, `docs/schema/components-output.schema.json`, `MD2S023`–`MD2S027`, conditional `components.js` | **done** | `tests/test_components.py`, `tests/test_new_cmd.py`, `components.js` = `14,211` bytes (`<= 14 KB`) |
| **46:** Badges, bracketed spans, TL;DR | `[Text]{.badge .variant}`, `::: tldr [Title]`, front-matter `tldr:` | **done** | `tests/test_components.py`, `tests/test_fixture_manifests.py` |
| **47:** Provenance header, source chips, prompt panel, `copy_markdown` | `src/md2site/pageheader.py`, `status`/`owner`/`date`/`branch`/`commit`/`pr`/`stale_after` (`MD2S026`), `sources` chips, `prompt:` panel, `assets/md/<page>.html.js`, `docs/provenance.md` | **done** | `tests/test_components.py`, `tests/test_new_cmd.py`, `docs/provenance.md` |
| **48:** Steps, compare, timeline, sortable tables, checklists, abbr/glossary | `ext_components.py`, `ext_tables.py`, `ext_tasks.py`, `ext_abbr.py`, `MD2S025` | **done** | `tests/test_components.py`, `tests/test_new_cmd.py` |
| **49:** Build-time SVG charts & `::: stats` | `chartmath.py`, `ext_charts.py`, `bar`/`hbar`/`line`/`sparkline`/`stacked=true`, `<details class="chart-data">`, `MD2S024`, `docs/charts.md` | **done** | `tests/test_components.py`, `tests/test_new_cmd.py` (`status` template) |
| **50:** Safe inline SVG & `svg_figure` | `svgsafe.py` allowlist under `html_policy: sanitize`, `![alt](x.svg){.inline}`, `MD2S021` | **done** | `tests/test_components.py` (`safe_svg`, `svg_figure`) |
| **51:** First-class HTML artifacts | `artifacts.py`, `templates/artifact.html`, `auto`/`true`/`false` (`MD2S027`), search indexing, link checking, `embed` sandbox (`name.raw.html`) & `standalone`, `docs/artifacts.md` | **done** | `tests/test_artifacts.py`, `tests/test_new_cmd.py` (`html-artifact`) |
| **52:** Cards & generated galleries | `::: cards [cols=N]`, `::: gallery from=DIR` (`tag`/`folder`/`status`/`none`), `500`-card cap, `docs/galleries.md` | **done** | `tests/test_cards_gallery.py` |
| **53:** `md2site new`, 11 templates, `RECIPES.md`, generated docs | `newcmd.py`, `templates_pack/` (11 templates + `index.toml`), `.md2site/templates/*.md` overrides, `skill/RECIPES.md` (`56` lines `<= 200`), `SKILL.md` (`67` lines `< 120`), `docs/templates.md` | **done** | `tests/test_new_cmd.py`, `md2site build docs --strict` |

---

## 2. Static Asset Budgets

| Asset | Measured Bytes | Budget / Notes |
|---|---:|---|
| `src/md2site/static/js/components.js` | `14,211` B | `<= 14 KB` (`14,336` B); loaded conditionally via `Page.needs` |
| `src/md2site/static/css/md2site.css` | `42,364` B | Combined site + component stylesheet |
| `src/md2site/static/js/app.js` | `16,727` B | Core UI script |
| `src/md2site/static/js/search-core.js` + `search.js` | `12,915` + `10,760` B | Search runtime |

---

## 3. Zero-Silent-Behaviour Audit

Audited `except`, `pass`, `continue`, and empty `return ""` across v0.5 modules (`components.py`, `pageheader.py`, `ext_components.py`, `ext_tables.py`, `ext_tasks.py`, `ext_abbr.py`, `ext_charts.py`, `svgsafe.py`, `artifacts.py`, `ext_gallery.py`, `newcmd.py`):

- **Zero bare `except:` and zero `pass` blocks** across all audited v0.5 modules.
- `artifacts.py`: catches `UnicodeDecodeError`, `_ArtifactCapExceeded`, `AssertionError`/`ValueError` and emits `MD2S027` / fail-closed metadata parsing.
- `svgsafe.py`: catches `_SvgCapExceeded` and fails closed with `MD2S021` diagnostics.
- `ext_charts.py`: catches `ValueError`, `json.JSONDecodeError`, `StopIteration` and emits `MD2S024` diagnostics with readable fallback output.
- `pageheader.py`: catches `ValueError`/`TypeError`/`OSError` for dates, git metadata, and missing source paths (`MD2S002`/`MD2S007`/`MD2S026`).
- `newcmd.py`: catches `ValueError`/`OSError` and raises `NewError` (CLI exit code `2`) on traversal, symlink escape, oversized user templates, or invalid `SOURCE_DATE_EPOCH`.

---

## 4. Verification, Fresh-Wheel & Hygiene Checks

- **Ruff:** `.venv/bin/ruff check src tests` and `.venv/bin/ruff format --check src tests` clean.
- **Docs strict build:** `.venv/bin/md2site build docs --strict` passes with `0 errors, 0 warnings`.
- **Fresh wheel (`0.5.0`):**
  - Built `md2site_cli-0.5.0-py3-none-any.whl` and `md2site_cli-0.5.0.tar.gz` via `python -m build`.
  - Wheel contains all 12 `templates_pack/` files, `skill/SKILL.md`, `skill/RECIPES.md`, and zero test files (`tests in wheel: []`).
  - Installed in clean venv (`/tmp/md2site-venv-54`): `md2site --version` -> `md2site 0.5.0`; `pip show md2site-cli` lists exact 5 runtime dependencies (`jinja2`, `markdown-it-py`, `mdit-py-plugins`, `pygments`, `watchdog`).
  - Smoke workflow in clean venv (`md2site components --json`, `md2site new status`, `md2site check`, `md2site build --strict`, `md2site explain MD2S024`) passed with `0 errors, 0 warnings`.
- **Repo hygiene:**
  - `git log --format=%s v0.4.0..HEAD | grep -E '\$\$|[0-9]{5,}'` clean.
  - `git grep -nE '/Users/|/home/|C:\\Users' src/` returns zero host path leaks.
- **Not run locally (deferred to CI / owner):**
  - Playwright `-m browser` / `axe-core` multi-engine checks (Playwright is not installed in local `.venv`; covered by `.github/workflows/browser.yml` and `ci.yml` `browser-smoke`).
  - Hypothesis fuzzing (`pytest.importorskip("hypothesis")`, skipped locally because `hypothesis` is in `[stress]` optional extras).
  - Manual `file://` interactive checklist and PyPI Trusted Publishing / `pipx`/`uvx` release verification ("needs Jay").
