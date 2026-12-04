# Prompt 09 — Consolidated fixtures, golden tests, site crawler, perf

**Goal:** lock the product's promises into tests that fail loudly: *zero dead internal references*, `file://`-safety, determinism, and speed.
**Depends on:** 07, 08. **Read first:** `AGENTS.md`, `PRD_v1.2.md` §4, §6.3, §6.4, §8, §12.
**Time box:** ~90 min. (Earlier prompts already added unit tests; this prompt adds the end-to-end safety net and fills gaps.)

## Tasks
1. **Canonical fixture tree** `tests/fixtures/site_full/` (small, committed, human-readable) with `docs/`, a sibling `src/` and `pyproject.toml` (so repo-file links resolve), covering **every row of PRD §6.3**:
   - nested folders, numeric prefixes (`01_`, `02_`), `README.md` index in one folder and `index.md` in another, front matter (`title`, `order`, `hidden`, `draft`, `aliases`), unicode and space filenames;
   - md links with/without fragments, directory links, same-page anchors, wikilinks (all variants incl. an ambiguous name and an alias), image embeds, doc assets (png, json);
   - links to `../src/server.py`, `../pyproject.toml`, with `#L42`, `#L42-L50` and `:42`; an image outside `docs/`;
   - alerts, task lists, footnotes, tables, fenced code (python, unknown lang, mermaid), link-looking text inside code spans and fences;
   - CRLF and UTF-8 BOM files.
   - A separate `site_broken/` tree **seeded** with one instance of each diagnostic `MD2S001`–`MD2S010` at known lines.
2. **`check --json` expectations:** assert `site_broken` yields exactly the seeded diagnostics (code, file, line, `suggestion` where applicable) and `site_full` yields **none**.
3. **Site crawler test (`test_site_crawl.py`):** build `site_full` for each `source_link_mode` and crawl every `.html` in `_site/`:
   - every internal `href`/`src` (ignore `http(s):`, `mailto:`, `tel:`, `vscode:`) resolves to an existing file (strip fragment; for `.html#id` also assert the id exists in the target);
   - **Principle scan** over all generated HTML/JS/CSS: no `type="module"`, no `fetch(`, no `href="/`/`src="/`, no `<base`, no external URL in `<head>`, no link ending in `/`, no absolute filesystem path (`/home/`, `C:\`, `/Users/`) except in `editor`-mode `vscode://` links;
   - `search-index.js` exists, starts with `window.__MD2SITE_INDEX__=`, and the payload parses;
   - Mermaid vendor file present **only** on sites with a mermaid page.
4. **Golden tests:** pick ~6 representative pages (index, deep page, alerts/tasks/footnotes, code/mermaid, link-heavy, wikilinks). Store expected **article-body HTML** under `tests/golden/`. Add a `--update-golden` pytest option in `conftest.py`; failures print a unified diff. Normalize nothing except line endings (output is deterministic by design).
5. **Determinism & idempotence:** build twice → identical tree hash and **0 files rewritten** the second time; resolve twice → no extra diagnostics; shuffle directory creation order in a tmp tree → identical output.
6. **Cross-platform bits:** unit tests using `PureWindowsPath` for editor-mode URIs and relative-path math; case-mismatch test guarded by a filesystem case-sensitivity probe so it runs correctly on macOS/Windows/Linux.
7. **Perf test (`test_perf.py`):** generate 100 pages programmatically; measure cold build; print the number; **warn** above 1.5 s (use `warnings.warn`), **fail** above 5 s. Mark with `@pytest.mark.perf` and include it in the default run.
8. **Coverage:** add `pytest-cov` to the dev extra; report coverage in CI output. Target **≥ 90 % for `links.py`, `wikilinks.py`, `paths.py`, `frontmatter.py`**, ≥ 80 % overall. Don't chase 100 %.
9. `tests/README.md` explaining fixtures, how to update goldens, how to add a diagnostic case.

## Acceptance criteria
- [ ] The crawler passes for all four link modes on `site_full`.
- [ ] `site_broken` produces exactly the seeded diagnostics (stable order).
- [ ] Deleting any fixture link target makes at least one test fail (spot-check two by hand and mention in the report).
- [ ] Tests pass locally; report the cold-build time for 100 pages and the coverage numbers.
- [ ] `ruff` clean.

## Out of scope
New features. If a test reveals a bug, fix it in the owning module with a focused commit (`fix(links): …`) and mention it in the report.

## Commit / handoff
`test: fixtures, goldens, crawler, perf` → push → report.
