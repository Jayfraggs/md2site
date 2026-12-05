# Prompt 14 — v0.2: Explicit `nav` ordering override in `md2site.config.json`

**Goal:** allow authors to define an explicit sidebar navigation tree via an optional `"nav"` key in `md2site.config.json`, while preserving automatic directory-based navigation when `"nav"` is omitted or `null`.
**Depends on:** 12 (`v0.1.0`). **Can run in parallel with:** 13, 15. **Read first:** `AGENTS.md`, `docs/PRD.md` §4, §6.2, §7, `src/md2site/config.py`, `src/md2site/nav.py`, `src/md2site/build.py`.
**Time box:** ~1.5 h.

## Modules you own
`src/md2site/config.py`, `src/md2site/nav.py`, `src/md2site/build.py`, `src/md2site/watcher.py`, `src/md2site/diagnostics.py`, `docs/configuration.md`, `tests/test_config.py`, `tests/test_scanner_nav.py`.

## Design (follow it)
1. **Config schema (`md2site.config.json`):**
   Add optional top-level key `"nav": null` to `default_config_dict()` and `Config.nav: tuple[NavConfigEntry, ...] | None = None` (using frozen dataclasses in `config.py`).
   Supported entry forms inside `"nav": [...]`:
   - **String leaf or auto-section:**
     - `"index.md"` or `"guide/setup.md"` — links to that page using its resolved `page.title`.
     - `"guide/"` (trailing `/`) — auto-populates that subfolder's existing auto-sorted subtree (index landing link + children).
   - **Object node:**
     - `{"label": "Getting Started", "page": "quickstart.md"}` — explicit label override for a page.
     - `{"label": "Guide", "page": "guide/index.md", "children": ["guide/setup.md", ...]}` — collapsible section with landing page and explicit children (`is_dir=True`).
     - `{"label": "Reference", "children": ["cli.md", "configuration.md"]}` — pure grouping section (`page=None`, `is_dir=True`).
   - Validation in `config.py`:
     - `nav` must be `null` or a JSON list; any invalid entry type, empty/missing `label` on a section without `page`, or unknown key inside an object raises `ConfigError` (CLI exit `2`).
     - Reject path traversal (`..`) or absolute paths in `nav` entries with `ConfigError`.
2. **Navigation builder (`nav.py`):**
   - Update signature: `build_nav(pages: list[Page], nav_config: Sequence[NavConfigEntry] | None = None) -> tuple[list[NavNode], list[Diagnostic]]` — **or** keep `build_nav(pages)` backwards-compatible by adding an optional `nav_config` parameter and a companion helper (e.g., `build_nav_with_diagnostics(pages, nav_config)`) so existing tests calling `build_nav(pages)` do not break. Record the API choice in `docs/decisions.md`.
   - When `nav_config is None`: run the exact existing automatic tree builder unchanged.
   - When `nav_config` is provided:
     - Build the `NavNode` tree strictly in the configured order.
     - Pages with `hidden: true` or `draft: true` (when `--drafts` is off) referenced in `nav` are skipped cleanly (or emit a warning if explicitly referenced while missing).
     - Missing page/folder paths referenced in `nav` emit a structured warning diagnostic (e.g., `MD2S011` or `MD2S001` targeting `md2site.config.json` with `difflib` suggestion — check `diagnostics.py` and document any new code in `docs/decisions.md` and `docs/cli.md`) and never crash the build.
     - **Never silently drop unreferenced pages from the build:** all scanned pages are still compiled to HTML and indexed for search (unless `search: false`); pages omitted from explicit `nav` simply do not appear in the sidebar (matching `hidden: true` behavior, and `breadcrumbs()` still produces a sensible fallback trail).
3. **Pipeline & incremental watch integration:**
   - Pass `config.nav` from `build.py` (and `watcher.py`) when constructing `site.nav`.
   - Ensure editing `md2site.config.json` triggers a full rebuild in `watcher.py` (already does — verify with a test).
4. **Sidebar, breadcrumbs & prev/next:**
   - Verify `flatten(nav)` follows the explicit `nav` document order for prev/next links.
   - Verify `<details>/<summary>` opens active ancestors and sets `aria-current="page"` with JS disabled.

## Tasks
1. Add frozen `NavConfigEntry` dataclass and strict validation for `"nav"` in `src/md2site/config.py`.
2. Implement explicit `nav` tree construction (plus `"dir/"` auto-section expansion and missing-target diagnostics) in `src/md2site/nav.py`.
3. Wire `config.nav` through `src/md2site/build.py` and `src/md2site/watcher.py`, attaching any nav diagnostics to `site.diagnostics`.
4. Document the `"nav"` schema and examples in `docs/configuration.md`.
5. Add comprehensive unit and integration tests.

## Tests
- `tests/test_config.py`:
  - `nav: null` / omitted → `cfg.nav is None`.
  - Valid string entries, `"dir/"` entries, labeled pages, nested sections (`page` optional).
  - Invalid `nav` types, empty object, bad keys, `../escape.md`, `/abs.md` → `ConfigError`.
- `tests/test_scanner_nav.py`:
  - Explicit ordering overrides front-matter `order` and numeric filename prefixes.
  - Custom `label` overrides page title in sidebar and breadcrumbs without mutating `page.title` in `<title>`/`<h1>`.
  - `"guide/"` auto-expands subfolder in deterministic order.
  - Unlisted page is still built & searchable, and `breadcrumbs(nav, unlisted_page)` works.
  - Missing page path in `nav` emits diagnostic with suggestion and does not crash.
  - `flatten(nav)` drives prev/next links in configured order; `<details open>` highlights active ancestor in rendered HTML.

## Acceptance criteria
- [ ] Existing sites without `"nav"` produce byte-identical output.
- [ ] Explicit `"nav"` controls sidebar hierarchy, labels, breadcrumbs, and prev/next order cleanly (still works with JS disabled and from `file://`).
- [ ] Invalid `"nav"` config exits `2`; missing page references emit structured diagnostics (`--strict` catches them).
- [ ] `ruff check .`, `ruff format --check .`, `pytest -q`, and `md2site build docs --strict` pass.

## Out of scope
External URLs inside sidebar nav, multi-version nav switching, automatic sidebar collapse persistence via `localStorage`.

## Commit / handoff
`feat(nav): support explicit nav ordering override in config` → push → report.
