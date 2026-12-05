# Prompt 13 — v0.2: Query parameters in local document & asset links

**Goal:** strip and preserve `?query` parameters cleanly when resolving local `.md` document links, doc assets, and repo-file links, while keeping percent-encoded literal `?` (`%3F`) filenames working.
**Depends on:** 12 (`v0.1.0`). **Can run in parallel with:** 14, 15. **Read first:** `AGENTS.md`, `docs/PRD.md` §4 & §6.3, `src/md2site/links.py`.
**Time box:** ~45 min.

## Modules you own
`src/md2site/links.py`, `tests/test_links_and_diagnostics.py`, `tests/test_site_crawl.py`.

## Context
During the v0.1.0 final audit (`docs/AUDIT.md`), links such as `[Setup](./setup.md?tab=unix#install)` triggered `MD2S002` because `_extract_path_fragment_and_lines` split `#fragment` and `:line` but left `?tab=unix` attached to the filesystem path lookup. At the same time, filenames containing a literal `?` written in percent-encoded form (`./why%3F.md`) must still decode and resolve to `why?.md` → `./why%3F.html`.

## Design (follow it)
1. **Extend `Resolution`** in `src/md2site/links.py`:
   - Add `query: str | None = None` (the raw query substring *without* leading `?`, preserving original key/value order and encoding; `None` if no `?` was present, `""` if trailing empty `?` was present — decide and document whether empty `?` is dropped or preserved in `docs/decisions.md`).
2. **Split order in `_extract_path_fragment_and_lines`** (rename or return a small frozen dataclass `_ParsedHref` if cleaner):
   - First split `#fragment` (`href.split("#", 1)`).
   - Next split `?query` from the pre-fragment part **before** `unquote(...)` so a literal `%3F` in a filename stays part of the path while an unescaped `?` starts the query string.
   - Then extract `:line` suffix from the remaining path part (only on the path part, never inside `?query`).
3. **Emit order when rewriting URLs in `resolve_site`:**
   - Re-append `?{res.query}` **before** `#{fragment}` for:
     - `page` links: `./setup.html?tab=unix#install` (anchor validation still validates `#install` against `setup.md`'s headings).
     - `doc_asset` links & images: `./diagram.png?v=2` (copies `diagram.png` on disk without `?v=2` in the filename).
     - `repo_file` links (`relative`, `remote`, `auto`): preserve `?query` before `#L42` when present (`editor` mode ignores `?query` since editor URIs open local files by path and `:line`).
   - Do **not** alter `external`, `mailto_tel`, `anchor`, `empty`, `javascript:`, or `data:` links.
4. **Crawler compatibility (`tests/test_site_crawl.py`):**
   - Ensure the internal-link crawler already strips `?query` before checking the target path on disk (verify and keep strict: never allow `?query` to mask a missing file).

## Tasks
1. Update `Resolution` and the href-splitting helper in `src/md2site/links.py` to separate `?query` cleanly prior to `unquote()` and path resolution.
2. Update `resolve_relative` and `resolve_site` (both `link_open` and `image` branches, plus `_format_relative_fs_url` / `format_remote_url` as needed) to propagate `query` and re-attach `?{query}` before `#{fragment}`.
3. Verify idempotency: running `resolve_site` twice does not double-append `?query`.
4. Add focused unit tests and an end-to-end crawl fixture case.

## Tests
Add to `tests/test_links_and_diagnostics.py` (and `tests/test_site_crawl.py` if appropriate):
- `[Setup](./setup.md?tab=unix)` → `./setup.html?tab=unix` (zero diagnostics).
- `[Setup](./setup.md?tab=unix#install)` → `./setup.html?tab=unix#install` with valid anchor, and emits `MD2S005` when `#missing` is invalid.
- `[Dir](./guide/?view=full)` → `./guide/index.html?view=full` (never bare directory).
- `![Diagram](./diagram.png?v=2)` → copies `diagram.png` and emits `src="./diagram.png?v=2"`.
- `[Code](../src/app.py?raw=1#L10)` in `relative`, `remote`, `auto`, and `editor` modes.
- `[Question](./why%3F.md)` and `[Question](./why%3F.md?a=1)` → `./why%3F.html` and `./why%3F.html?a=1` (literal `?` filename unaffected).
- `[Broken](./missing.md?foo=bar)` → `MD2S001` (not `MD2S002`), suggestion matches `setup.md`-style near-miss without `?foo=bar` confusing `difflib`.

## Acceptance criteria
- [ ] Local `.md` links and assets with `?query` resolve cleanly with zero false `MD2S002` warnings.
- [ ] Percent-encoded `%3F` filenames continue to pass without regression.
- [ ] Rewritten URLs always place `?query` before `#fragment` and never start or end with `/`.
- [ ] `ruff check .`, `ruff format --check .`, and `pytest -q` pass.

## Out of scope
Wikilink query syntax, exact inline line numbers (Prompt 16), external `--out` repo-file handling (Prompt 17).

## Commit / handoff
`fix(links): preserve query parameters on local document and asset links` → push → report.
