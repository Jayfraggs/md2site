# Prompt 11 — CI, packaging, release

**Goal:** a green CI matrix, a verified wheel, a tagged `v0.1.0` GitHub release, and a published (or ready-to-publish) package.
**Depends on:** 01–10. **Read first:** `AGENTS.md`, `PRD_v1.2.md` §8, §11, §12.
**Time box:** ~90 min plus manual checks.

## Tasks (agent)
1. **Expand `.github/workflows/ci.yml`:**
   - Trigger on push to `main` and on pull requests.
   - Matrix: `os: [ubuntu-latest, windows-latest, macos-latest]` × `python: ["3.11", "3.12", "3.13"]`; steps: checkout, setup-python (with pip cache), `pip install -e ".[dev]"`, `ruff check .`, `ruff format --check .`, `pytest -q --cov=md2site`.
   - **Dogfood job (Ubuntu, 3.12):** `md2site build docs --strict`; upload `docs/_site` as an artifact.
   - **Package job:** `python -m build`, `twine check dist/*`, create a clean venv, `pip install dist/*.whl`, run `md2site --version` and a zero-config `md2site build` on a tiny temp folder; assert the output contains `index.html`, `assets/md2site.css`, and (for a page with a mermaid block) `assets/vendor/mermaid.min.js`.
   - Pin third-party actions to current major versions (check the latest majors rather than assuming) and set least-privilege `permissions:`.
2. **`release.yml`:** triggers on tags `v*`; verifies the tag equals the package version; builds sdist + wheel; creates a GitHub Release (notes from the matching `CHANGELOG.md` section) attaching both; publishes to PyPI with **Trusted Publishing** (`pypa/gh-action-pypi-publish`, `permissions: id-token: write`, `environment: pypi`). The PyPI step must be skippable without failing the release (e.g. guarded by a repository variable `PUBLISH_TO_PYPI == 'true'`).
3. **Optional (COULD, do last):** `pages.yml` that builds `docs/` with `--mode remote` (set `remote_repo_url` in the docs config) and deploys to GitHub Pages using the official Pages actions. Skip if short on time and note it in `docs/TODO.md`.
4. **Versioning & changelog:** bump to `0.1.0`; write `CHANGELOG.md` (Keep a Changelog format) with the real feature list and the **known limitations** (inline-link line numbers are approximate; `relative` mode requires `_site/` inside the checkout; `search` index grows with content; no plugin system).
5. **Packaging checks:** wheel size reported (Mermaid is the bulk); `THIRD_PARTY_LICENSES.md` included; `md2site --version` equals `0.1.0`; sdist contains tests and fixtures; `python -m build` is reproducible enough that a second run has the same file list.
6. **README update:** replace the `TODO(11)` install placeholder with the PyPI install instructions (`pipx install md2site-cli`, `uvx --from md2site-cli md2site build`) **only if publishing is enabled**; otherwise keep the git-based install and add a "coming to PyPI" note.
7. **Tag only when everything is green:** `git tag -a v0.1.0 -m "md2site v0.1.0"` and push the tag. If CI fails, fix first; never tag a red `main`.

## Human steps (list these in your report as "needs Jay")
1. **PyPI name:** `md2site` is taken by another project; this repo uses `md2site-cli` (was free on 2026-12-04 — re-verify at `https://pypi.org/project/md2site-cli/` right before publishing; if taken, change `name` in `pyproject.toml`).
2. **Trusted Publisher:** on PyPI, *Your projects → Publishing → Add a new pending publisher*: owner `Jayfraggs`, repository `md2site`, workflow `release.yml`, environment `pypi`, project `md2site-cli`. In the GitHub repo create environment `pypi`, and set repo variable `PUBLISH_TO_PYPI=true`.
3. (Optional) enable GitHub Pages (Source: GitHub Actions) for `pages.yml`.

## Manual pre-release checklist (needs a real browser — do this on a built `docs/_site` opened via `file://`)
Run in **Chromium and Firefox** (Safari if available). Tick each and paste results into the report:
- [ ] Sidebar expands/collapses; current page highlighted; deep page loads CSS and nav correctly (check a page 2+ levels deep).
- [ ] Theme toggle works, persists across reload, and there is **no white flash** when reloading in dark mode.
- [ ] Ctrl/Cmd+K opens search; typing finds a page by title, heading, and body text; Enter navigates; Esc closes; no console errors.
- [ ] Mermaid diagram renders, and re-renders after switching theme.
- [ ] Copy button copies a code block (paste somewhere to verify).
- [ ] A source-file link opens (or downloads) the right file in `relative` mode; an `editor`-mode link triggers the IDE prompt.
- [ ] Mobile width (devtools ≈ 375 px): drawer works; no horizontal page scroll.
- [ ] Print preview hides chrome and looks sane.
- [ ] Network tab shows **zero** external requests.

## Acceptance criteria
- [ ] CI green on all matrix cells and the dogfood/package jobs.
- [ ] `v0.1.0` tag pushed; GitHub Release exists with wheel + sdist attached and changelog notes.
- [ ] Either the package is on PyPI and `pipx install md2site-cli` works in a clean environment, **or** the report clearly states what remains for Jay and the git-based install is documented.
- [ ] README install section matches reality.

## Out of scope
New features, refactors.

## Commit / handoff
`ci: matrix, dogfood, package smoke`, `ci: release workflow`, `chore(release): 0.1.0` → push (+ tag) → report with CI run URLs.
