# Prompt 18 — v0.2: Release, docs refresh & final verification

**Goal:** bring documentation, `CHANGELOG.md`, version metadata, and the audit record up to date for `v0.2.0`, verify full cross-platform CI, and tag `v0.2.0`.
**Depends on:** 13, 14, 15, 16, 17. **Read first:** `AGENTS.md`, `docs/AUDIT.md`, `docs/TODO.md`, `CHANGELOG.md`, `README.md`.
**Time box:** ~45 min.

## Modules you own
`src/md2site/__init__.py`, `CHANGELOG.md`, `README.md`, `docs/*.md`, `tests/test_release_metadata.py`.

## Tasks
1. **Docs & README sync:**
   - Ensure `docs/configuration.md`, `docs/link-resolution.md`, `docs/search-and-mermaid.md`, `docs/cli.md`, and `README.md` accurately reflect all v0.2 additions (`?query` preservation, explicit `nav` config, `max_highlight_bytes`, `search.max_index_bytes`, exact inline diagnostic line numbers, external `--out` handling + `MD2S011`).
   - Update `docs/TODO.md` checking off completed v0.2 items.
2. **Version & Changelog:**
   - Bump `__version__ = "0.2.0"` in `src/md2site/__init__.py`.
   - Add a `## [0.2.0] - YYYY-MM-DD` section to `CHANGELOG.md` (Keep a Changelog format: `Added`, `Changed`, `Fixed`, updated `Known Limitations` removing resolved v0.1.0 limitations).
   - Update `docs/AUDIT.md` with a concise v0.2 addendum recording fresh-wheel verification results for Prompts 13–17.
3. **Fresh-clone & wheel verification:**
   - Build sdist + wheel (`python -m build`) in a fresh clone, install the wheel in a clean venv, verify `md2site --version` prints `md2site 0.2.0`, verify `md2site check docs --json` reports 0 diagnostics, run `md2site build docs --strict`, and run `tests/test_perf.py`.
4. **CI green before tagging:**
   - Commit and push to `origin main`.
   - Wait for all GitHub Actions CI jobs (`ubuntu-latest`, `windows-latest`, `macos-latest` × Python `3.11`–`3.13`, `dogfood`, `package`) to pass.
   - Tag `git tag -a v0.2.0 -m "md2site v0.2.0"` and push tag `origin v0.2.0`; verify the `release.yml` workflow succeeds and attaches wheel + sdist to GitHub Release `v0.2.0`.

## Tests
- `ruff check .` and `ruff format --check .` clean.
- `pytest -q --cov=md2site --cov-report=term-missing` green (including `tests/test_release_metadata.py` and `tests/test_readme_and_docs.py`).
- `md2site check docs --json` → 0 errors, 0 warnings.

## Acceptance criteria
- [ ] `__version__ == "0.2.0"`, matching `CHANGELOG.md` and git tag `v0.2.0`.
- [ ] All 11 CI jobs green on `main` prior to tagging.
- [ ] GitHub Release `v0.2.0` created cleanly with wheel and sdist attached.
- [ ] Clean working tree (`git status --short` empty; no `_site/`, `dist/`, or `.venv/` tracked).

## Out of scope
New features beyond Prompts 13–17, modifying PyPI / GitHub Pages settings (owner-controlled).

## Commit / handoff
`chore(release): 0.2.0` → push `main` → verify CI → push tag `v0.2.0` → report with CI & Release URLs and commit hashes.
