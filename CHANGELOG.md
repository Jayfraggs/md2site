# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.0.0rc1] - 2026-12-20

### Added

- Per-line code annotations (`src/md2site/ext_codenotes.py`, `code_notation: {"markers": true, "notes": true}`): `[!code highlight|++|--|warning|error|focus[:N]]` markers via Pygments comment tokens (with bounded quote-aware fallback for lexers missing or over `max_highlight_bytes`), `[\!code ...]` escaping, numbered `(1)`–`(99)` note callouts paired with a trailing ordered list, progressive-enhancement popovers in `components.js`, `app.js` `extractCodeCopyText` skipping `remove` lines/markers/line numbers, and `MD2S028`–`MD2S031` diagnostic catalog definitions + `docs/maintaining.md`.
- Mermaid click-through and diagram notes (`src/md2site/mermaid_ext.py`, `mermaid_interactive: true`): build-time `click` directive parsing and link resolution via `links.py` (`data-links` sorted-key JSON), rejection of `call` callbacks and `javascript:`/`data:`/`vbscript:` targets (`MD2S025`), `mermaid notes` definition-list pairing (`data-notes` + `class="diagram-notes"`), and safe runtime wiring in `mermaid-init.js` keeping `securityLevel: "strict"`.
- Generated design-system page, token export, and contrast linting (`src/md2site/tokens.py`, `contrast.py`, `ext_designsystem.py`, `design_system` config): bounded CSS custom-property scanner with `var()` cycle detection, WCAG 2.x contrast engine with HSL lightness suggestions (`MD2S028`), `::: design-system [all|colors|typography|spacing|components]` container with light/dark swatches and specimens, `assets/design-tokens.{json,css}` DTCG/CSS exports, `md2site tokens [--format json|css|md] [--out FILE]`, `design-system` template, and dogfood `docs/design-system.md`.
- Experimental sandboxed widgets (`src/md2site/widgets.py`, `static/js/widget-sdk.js`, `static/js/widgets.js`, `widgets` config): hand-written fence parser with `src` traversal checks, whole-document rejection, and one-diagnostic-per-fence `MD2S029` fallback; opaque-origin `sandbox="allow-scripts"` iframe with exact PRD §5 inner CSP and feature-policy denials; `csp: true` / `sanitize` / `escape` auto-disable policy (`MD2S030`); frozen `window.md2site` SDK (`≤ 4 KB`); host-validated `postMessage` bridge (`≤ 8 KB`, conditionally loaded via `needs`) with rate limiting, violation cutoff, state persistence, and host-owned Copy/Download/Reset/Reload toolbar; `docs/threat-model.md` and `docs/widgets.md`.
- Widget hardening (Prompt 59): null-prototype `parseStoredState()` hardening with invalid/oversized state discard notice in `widgets.js`; bounded advisory `MD2S030` lint hints (`find_widget_lint_hints`); `widget-page` template (`md2site new widget-page PATH`); adversarial browser isolation suite (`tests/browser/test_widget_isolation.py`, 62 cases + HTTP/TCP canaries); stress/budget suite (`tests/stress/test_widgets_stress.py`); and root `SECURITY.md`.

## [0.5.0] - 2026-12-15

### Added

- Single-source-of-truth component catalog (`src/md2site/components.py`), `md2site components [NAME] [--examples] [--json]` CLI with `docs/schema/components-output.schema.json` and `template_usage`, generated `docs/components.md`, and diagnostics `MD2S023`–`MD2S027` in `diagnostics_catalog.py`.
- Conditional `assets/components.js` loading (`Page.needs`, `14,211` bytes <= 14 KB cap) with `window.md2site.copyText` and `window.md2site.onReady`, plus semantic light/dark CSS tokens (`--badge-*`, `--surface-raised`, `--tldr-*`, `--chart-1..8`) verified against WCAG 2.1 AA contrast.
- Bracketed spans (`[text]{.class #id}`), status badges (`.badge` with `neutral`/`info`/`success`/`warning`/`danger`/`accent`), and `::: tldr [Title]` / front-matter `tldr:` boxes.
- Provenance page header (`src/md2site/pageheader.py`) rendering `status`, `owner`/`author`, `date`/`updated`, `branch`, `commit`, `pr`, `generated_by`, `generated_at`, `stale_after` (`MD2S026`), `sources`/`files_read` chips (`relative`/`editor`/`remote`/`auto`, `MD2S002`/`MD2S007` at exact front-matter lines), collapsible `prompt:` panel (`prompt_max_bytes`, `MD2S021`), and `copy_markdown` lazy `assets/md/<page>.html.js` payloads (enabled by default in `md2site init`).
- Structure components (`src/md2site/ext_components.py`): `::: steps [open]` with `file:line` chips, print auto-expand, and `#step-` deep-link opening; `::: compare [Title]` with `{ .recommended }` and `.compare-pros`/`.compare-cons`; `::: timeline [Title]` with ISO `<time>` validation and severity levels; `MD2S025` misuse fallback.
- Interactive tables, checklists, and abbreviations (`ext_tables.py`, `ext_tasks.py`, `ext_abbr.py`): `{ .sortable }` / `{ .filterable }` tables with `scope="col"` and `tables.sortable_max_rows`; `{ .interactive }` / `interactive_tasks` persistent checklists with `localStorage` (`site_id`), **Copy checked as Markdown**, and **Reset**; `*[ABBR]: Expansion` and site-wide `glossary` linear trie scanner (`MAX_GLOSSARY_TERMS = 5000`) with keyboard/touch popovers.
- Build-time SVG charts (`chartmath.py`, `ext_charts.py`) supporting `bar`, `hbar`, `line`, `sparkline`, and `stacked=true` from CSV or JSON with deterministic `Decimal` formatting, `--chart-1..8` + non-colour hatch/dash encodings, `<details class="chart-data">` table fallbacks, `MD2S024` error fallbacks, and `::: stats` metric cards (`MD2S025`).
- Safe inline SVG sanitizer (`svgsafe.py`) under `html_policy: sanitize` (allowlisted elements/attributes/styles, canonical attribute case restoration, 5,000-element / 500 KB / 64-depth caps, `aria-hidden="true"` for decorative SVGs, `MD2S021` diagnostics) and `![alt](x.svg){ .inline }` `<figure class="svg-figure">` embedding with **Copy SVG** in `components.js`.
- First-class HTML artifact pages (`artifacts.py`, `templates/artifact.html`): discovery (`auto` / `true` / `false`, `MD2S027`), `<meta name="md2site:*">` + optional `.html.md` sidecar, search indexing, internal/resource link checking (`MD2S001`/`MD2S002`/`MD2S005`/`MD2S023`), `embed` sandboxed `<iframe>` (opaque origin by default, `name.raw.html`, hash forwarding, fullscreen/copy-link) and `standalone` mode.
- Cards and generated galleries (`ext_components.py`, `ext_gallery.py`): `::: cards [cols=N]` responsive grids (with non-link cards and nested-link flattening) and `::: gallery from=DIR` grouped by `tag`/`folder`/`status`/`none` with jump navigation, Unicode tag merging, `500`-card cap, graph inbound links, and `docs/galleries.md`.
- `md2site new TYPE PATH` (`newcmd.py`) with 11 packaged templates (`templates_pack/`), `.md2site/templates/*.md` user overrides (<= 64 KB), YAML/HTML-safe single-pass `{{var}}` substitution, `SOURCE_DATE_EPOCH` determinism, generated `docs/templates.md` and `skill/RECIPES.md` (installed alongside `SKILL.md` by `init --with-skill`).

### Migration Notes

- **HTML discovery (`artifacts.enabled: "auto"`):** `.html` files outside `artifacts.paths` without `<meta name="md2site:artifact" content="true">` remain untouched in output, and now emit one `MD2S027` `info` diagnostic.
- **`md2site init`:** Newly initialized configs set `"copy_markdown": true` by default (existing sites are unaffected unless opted in).
- **SVG under `html_policy: "sanitize"`:** Allowlisted inline `<svg>` elements now survive sanitization instead of being stripped.

### Known Limitations & v0.6 Backlog

- **Known limitations:** Interactive `components.js` features (`sortable`, `filterable`, `interactive` checklists, copy buttons) require JavaScript (all fall back to readable static HTML when JS is disabled); `md2site-cli` keeps 5 runtime dependencies (`markdown-it-py`, `mdit-py-plugins`, `pygments`, `jinja2`, `watchdog`).
- **Ranked v0.6 backlog:** (1) Slide-deck mode; (2) Sandboxed widget API with export helper; (3) Annotation/feedback loop; (4) Quiz and reply-assembler blocks; (5) Per-line code annotations; (6) Mermaid click-through; (7) Generated design-system page; (8) Bundle + dated collections + Atom feed; (9) Artifact auto-resize and thumbnails.

## [0.4.0] - 2026-12-13

### Added

- Opt-in strict allowlist raw-HTML sanitizer (`"html_policy": "sanitize"`, alongside `"allow"` and `"escape"` replacing legacy `allow_html`) in `src/md2site/sanitize.py`: filters Markdown-authored raw HTML with size (`1 MB`) and nesting (`256`) fail-closed caps, obfuscated-URL validation, `target="_blank"` `rel="noopener noreferrer"` hardening, `MD2S021` `info` summaries, >=102 OWASP-family XSS vectors + 3-engine Playwright verification, Hypothesis tag-soup fuzzing, and `docs/security.md`.
- Safe site extension points (`src/md2site/extensions.py`): `head_html`, `body_end_html` (inline or `@file`), `extra_css`, `extra_js`, `extension_allow_remote` guard, `templates_dir` (`ChoiceLoader` + `StrictUndefined` + required-block check in `md2site check`), extracted `partials/header.html` and `partials/footer.html`, and warm-cache extension fingerprinting.
- Opt-in strict Content-Security-Policy `<meta>` emission (`"csp": false` default) using exact UTF-8 SHA-256 hashes of built-in inline theme/KaTeX scripts and styles (`style-src` widens to `'self' 'unsafe-inline'` strictly on pages rendering Mermaid diagrams), verified across Chromium, Firefox, and WebKit on `file://`.
- Opt-in Obsidian vault parity (`"obsidian": true`, default `false` preserving byte-identical output for non-Obsidian sites; `src/md2site/obsidian.py`): `^blockid` anchors across blocks/headings/rows and `[[Note#^blockid]]` links, recursive `![[Note]]` / `![[Note#Heading]]` / `![[Note#^blockid]]` transclusions (depth-5 cap, cycle protection via `MD2S017`, non-duplicated DOM IDs, image dimension aliases `|300` / `|300x200`, audio/video/PDF embeds, `"type": "embed"` graph edges & backlinks), inline `#tag` and `#nested/tag` hierarchy propagation to tag indexes and search keywords, `O(N)` `%%...%%` comment stripping with preserved line numbers, foldable `> [!type]-/+` & custom callouts, `.canvas` skip notice and plain-code rendering for `dataview`/`dataviewjs`/`tasks`/`query` blocks (`MD2S016`), plus `tests/fixtures/vault_realistic/` (`34` notes), linearity/Hypothesis/stress benchmarks, and `docs/obsidian.md`.
- Search quality: richer index (`aliases`, `keywords`, quantised in-degree, heading levels), query language (`"phrase"`, `-negation`, `tag:`, `title:`, `in:`), heading hierarchy and grouped section hits, inverted-index scoring with time-sliced preparation, conservative English stemming, Damerau–Levenshtein fuzzy matching with *Did you mean* suggestions, CJK bigram tokenization, `/` shortcut, `search.fuzzy` / `search.stemming` config, `search-core.js` split (search JS budget raised to 28 KB), curated relevance suite with ratchet, and a Python reference scorer verified against Chromium, Firefox, and WebKit.
- Incremental warm build cache (`<output_dir>/.md2site-cache/` with dependency fingerprints, stat shortcuts, hash-trailed atomic writes, Hypothesis stateful equivalence proof, and `md2site watch` reuse), `md2site clean`, `--no-cache`, and optional `--jobs N|auto` parallel parsing/rendering (`jobs: 1` default).
- `md2site check --external [--refresh] [--allow-private]` (and `fix --external`): opt-in, cached (`external.json`), polite, SSRF-safe `http(s)` link checking via stdlib `extcheck.py`; new `MD2S018`, `external_check` config, and optional `external` block in `--json` output. See [Checking External Links](docs/checking-links.md).
- Navigation import (`src/md2site/navimport.py`, `nav_from`: `"auto"` / `"mkdocs"` / `"summary"` / `"sidebar"` / `"none"`, `nav_unlisted`: `"append"` / `"hide"`): imports `SUMMARY.md` (mdBook), top-level `nav:` from `mkdocs.yml` (isolated in linear O(N) Python with `MD2S009` on unsupported constructs inside `nav:` and silent skipping outside `nav:`), and `_sidebar.md` (Docsify), excludes active nav files from built pages, preserves imported sidebar + Prev/Next labels, emits synthetic section index pages (`<dir>/index.html` or `_sections/<slug>.html`) for both full and windowed builds without JS, invalidates watch rebuilds on external `nav_source` edits, and adds `MD2S020` missing/duplicate/draft diagnostics (`rust-lang/book` and `squidfunk/mkdocs-material` import full navigation cleanly with zero `MD2S020`).
- Bounded `O(N)` MDX-lite support (`src/md2site/mdx.py`, `mdx: true` default): scans `.mdx` files (`.md` -> `.mdx` -> `.markdown` clean-link precedence), strips top-level ESM `import`/`export` and `{/* ... */}` comments, renders Docusaurus `<Tabs>`/`<TabItem>` to accessible synced tabs, emits safe `data-prop-*` placeholders for custom JSX components, keeps `{expr}` literal, and emits one `MD2S016` `info` notice per modified `.mdx` file (`facebook/docusaurus` corpus now builds all `89` `.mdx` pages with `0` `import` or `<Tabs>` leaks).
- Build-time include expansion (`src/md2site/includes.py`, `includes: {enabled, max_depth, max_bytes, roots}`): expands `{{#include}}`, `{{#rustdoc_include}}` (stripping `#` hidden lines), `{{#playground}}`, and PyMdown `--8<--` across `["file", "docs", "repo"]` roots with symlink/root confinement, per-build `IncludeCache`, cycle/depth/byte/storm caps (`MD2S017`), `LineOriginMap` diagnostic remapping `(via path:line)`, and `watcher.py` include dependency invalidation (`rust-lang/book` expands with `0` `{{#` leaks).
- Shared linear foreign-syntax detectors (`src/md2site/foreign.py`, `foreign_syntax_warnings: true` default) unified with `md2site doctor`, emitting at most one `MD2S016` `info` notice per page per family across Liquid, Hugo shortcodes, mdBook directives, ESM/JSX in `.md`, MyST/Sphinx, and Docsify/Kramdown.
- `info` diagnostic level (`summary.infos`, `-v`/`--verbose` visibility, `check-output.schema.json` update, never failing `--strict` or `hook`), promoting `MD2S016` and `MD2S021` to `info` and adding `MD2S022` for stale/invalid suppressions or baselines.
- Config `ignore` glob suppressions (O(R + D) bucketed linear matching), inline suppression comments (`<!-- md2site-ignore -->`, `-file`, `-start`/`-end`, code/fence-immune), and deterministic line-number-independent count-aware baselines (`md2site check --baseline` / `--update-baseline`, `build --strict --baseline`).
- Read-only `md2site doctor [PATH] [--json]` command with schema (`docs/schema/doctor-output.schema.json`), extensible foreign-syntax detector registry, and live in-memory re-checked configuration recommendations (`docs/adopting.md`).
- Front-matter URL alias resolution (`permalink`, `url`, `slug`, `aliases`, `redirect_from` via `src/md2site/aliases.py`) with `MD2S019` collision diagnostics, segment-boundary `url_prefix` stripping, longest-prefix-first `link_map` rewrites, glob `link_ignore` patterns, and static HTML meta-refresh redirect stubs + Netlify `_redirects` emission (`redirects.enabled`, `redirects.formats`, `src/md2site/redirects.py`).
- Linear-time Thompson-NFA POSIX glob matcher (`src/md2site/globs.py`, zero regexes) powering `exclude` and `link_ignore`, closing the `P22` `_glob_to_regex` backtracking TODO.
- Full YAML-subset front matter parser (block scalars `|`/`>` with `-`/`+`/`1-9`, full/inline comments, multi-line plain/quoted strings, nested maps and lists of maps, multi-line flow collections, duplicate-key last-wins `MD2S009` warnings), TOML front matter (`+++ ... +++` via `tomllib`), comma-separated `tags` and nested `date` support, plus optional `pyyaml>=6` support (`pip install "md2site-cli[yaml]"` with `frontmatter.parser: "auto"`).
- Safe Pandoc/kramdown attribute lists (`src/md2site/attrs.py`, `attr_lists`, `attr_allowlist`) for headings, links, images, paragraphs, tight list items, lists, blockquotes, code fences, and GFM tables, with `align=...` -> `.md-align-*`, `target="_blank"` `rel="noopener"`, unconditional blocking of executable/dangerous attributes (`MD2S021`), and >=40 hostile corpus + Hypothesis property tests.
- Playwright multi-engine `file://` browser suite (`tests/browser/`, `pytest -m browser`) covering Chromium, Firefox, and WebKit across 6 representative sites (global offline isolation, dark-mode no-flash paint, sharded search vs `tests/search_ref.py` Python reference scorer parity across 22 queries, missing-shard error state, `<dialog>` lightbox keyboard/focus, content tabs, KaTeX MathML layout/contrast, windowed lazy nav-data loading, Mermaid theme re-render, and code copy excluding line numbers).
- Offline `axe-core` accessibility suite (`tests/vendor/axe.min.js`, test-only MPL-2.0) auditing 6 pages across light, dark, and mobile viewports, plus `.github/workflows/browser.yml` and fast `browser-smoke` CI job in `.github/workflows/ci.yml`.
- Bounded linear RFC 3986 URI scheme classifier (`scan_uri_scheme`), `AnchorIndex` tracking headings, footnotes (`fn*`/`fnref*`), and raw HTML `id=`/`name=` attributes, `MD2S016` per-extension notices for skipped doc-like files (`.mdx`, `.rst`, `.adoc`, `.txt`), and four additional pinned real-world corpora (`rust_book`, `docusaurus_docs`, `jekyll_docs`, `linux_insides`):
  - `mkdocs-material`: `104 -> 3` warnings (`0` syntax leaks except intentional attr/mdx cases); `vuejs/docs`: `7 -> 5` warnings (`0` errors, `0` broken HTML); `rust-lang/book`: `111` pages, `1` warning, `0` `{{#` leaks; `jekyll/jekyll`: `90` pages, `7` warnings; `linux-insides`: `82` pages, `0` warnings; `docusaurus_docs`: `89` `.mdx` pages, `0` `<Tabs>`/`import` leaks.

### Fixed

- Inverted-index stem lookup (`candIds`) and `stem_match` in `search-core.js` / `tests/search_ref.py` now handle symmetric silent-e stem equivalence (`sw+"e" === st || st+"e" === sw`, e.g., `"themeing"` matching `"theming"`).
- `load_warm_cache` and `save_warm_cache` now refuse symlink or non-directory `.md2site-cache` paths safely and emit `MD2S016` instead of crashing or following symlinks outside `output_dir`.
- Non-HTTP RFC 3986 URI schemes (`irc://`, `ftp://`, `ssh://`, `slack://`, `sms:`, etc.) now preserve their `href` byte-for-byte with `data-scheme="<scheme>"` without emitting false `MD2S001`/`MD2S002` errors; Windows drive paths stay local and dangerous schemes (`javascript:`, `data:`, `vbscript:`) remain neutralized.
- Query-only and fragment-only links (`?q=x`, `?q=x#frag`, `#frag`) now resolve to the current source page instead of falling back to a directory index, while `/?q=x` resolves to docs-root `index.html`.
- Links to files under excluded/hidden directories inside `docs_dir` (`.github/`, `.vscode/`, `node_modules/`, and user `exclude` globs) now resolve on disk as repo-file links (never copied to output, `MD2S006`/`MD2S007` enforced).
- Truthfulness improvements: `"directory has no index page"` diagnostics are now emitted only for real directories, and `MD2S005` messages cite IDs actually found on the target page alongside the closest suggestion.
- Search body-shard `onerror` handler in `search.js` now tracks `shardErrors` and displays a visible partial-index error state in `#search-status` (`data-shard-error="true"`) instead of failing silently.
- Moved `role="option"`, `id="search-opt-N"`, and `aria-selected` onto `<a class="search-result-link">` (with `role="none"` on `<li>`) in `search.js` to resolve ARIA `nested-interactive` violations.
- Added Tab/Shift+Tab focus trapping and explicit close-button focus to the `<dialog class="md2s-lightbox">` modal in `app.js`.
- Fixed WCAG 2.5.3 `label-content-name-mismatch` accessible names on `#search-open`, `#theme-toggle`, `#nav-toggle`, and `.search-close`, made horizontally scrollable `.math-display` blocks keyboard focusable in `math-init.js`, and updated `.search-modal mark` and `.code-block .highlight .hll` light/dark highlight colors to clear WCAG AA (`>= 4.5:1`).
- Excluded `docs/assets/*.mp4` from `[tool.hatch.build.targets.sdist]` in `pyproject.toml`, reducing `sdist` archive size from `9.1 MB` to `3.5 MB`.

### Migration & Known Limitations

- **`allow_html` -> `html_policy`:** Legacy `"allow_html": true/false` continues working automatically; prefer `"html_policy": "sanitize"` for untrusted Markdown and optionally add `"csp": true`. Conflicting combinations exit with code `2`.
- **`info` diagnostics & `--baseline`:** `MD2S016` and `MD2S021` are now `info` level (never failing `--strict`). Existing adopters can capture current warnings with `md2site check --update-baseline` and run `md2site check --strict --baseline`.
- **Single-file bundle / collections / feeds (Prompt 42):** Deferred from v0.4.0 scope per `PRD_v0.4_delta.md` §6 (tracked in `docs/TODO.md`).
- **Jinja `templates_dir` overrides:** Must preserve built-in required blocks (`content`, `toc_aside` in `base.html`) and avoid undeclared variables (`StrictUndefined`).

## [0.3.0] - 2026-12-06

### Added

- Clean, extensionless, `.html`/`.htm`, dotted-name (e.g. `/api/v1.2`), and trailing-slash directory link resolution controlled by `"link_style": "auto"` (default) vs `"strict"` (v0.2 behavior) in `md2site.config.json`.
- Diagnostic `MD2S012` warning (emitted once per source page + target) when an extensionless link resolves ambiguously because both `P.md` and `P/index.md` exist (`P.md` takes precedence).
- Classification of protocol-relative (`//cdn/x`) URLs as external links and `javascript:` / `data:` URIs as ignored non-local schemes, plus top-of-page `#` anchors without false `MD2S005` warnings.
- Verbatim regression corpora (`vitepress_links`, `mkdocs_syntax`), `tests/implemented_features.txt` feature gate, and pytest manifest runner (`tests/test_fixture_manifests.py`).
- Opt-in subprocess stress & adversarial test suite (`tests/stress/`, `pip install -e ".[dev,stress]"`) covering data-driven TOML budgets (`budgets.toml`), scaling benchmarks (250–8,000 pages + log-log slope checks), hostile Markdown catalog, AST-audited ReDoS linearity checks, SIGKILL/concurrency/mutation chaos tests, filesystem edge cases, baseline regression guard, and `docs/stress-testing.md`.
- Property-based Hypothesis fuzz suite (`tests/stress/test_fuzz_properties.py`, 10 parser/linker/search/determinism invariants across `ci` and `nightly` profiles) plus `tests/stress/regressions/`.
- Hostile HTTP dev-server & live-reload SSE stress suite (`tests/stress/test_server_stress.py`) and 500-page `watch` storm stress suite (`tests/stress/test_watch_stress.py`).
- Pinned real-world OSS documentation regression ratchet (`tests/stress/corpora.toml`, `tests/stress/test_realworld.py`) with site crawler and rendered-article syntax-leak oracle (`vuejs/docs` reduced from `754` total warnings / `577` `MD2S001` to `7` warnings / `0` `MD2S001`; `mkdocs-material` builds with `0` errors and `0` syntax leaks).
- Optional Playwright `file://` headless browser smoke suite (`pip install -e ".[browser]"`, `tests/stress/test_browser_smoke.py`), Markdown summary renderer (`tests/stress/report.py`), and `.github/workflows/stress.yml`.
- Windowed sidebar navigation (`nav_mode`: `"auto"`/`"full"`/`"windowed"`, `nav_window_threshold`, `nav_sibling_limit`) generating bounded sibling trees, synthetic directory `index.html` fallback pages, and lazy `assets/nav-tree.js` + `assets/nav-data.js` hydration over `file://`.
- Sharded search index emission above `search.shard_threshold_bytes` (`400000` default) splitting metadata (`assets/search-index-meta.js`) from ~200 KB body shards (`assets/search-body-N.js`) loaded asynchronously on modal open.
- Bounded front matter scanning (`max_front_matter_bytes`: `262144` default) and grouped/capped terminal diagnostics (`max_diagnostics_shown`: `200` per code default with `(+N more on this page)` repeat collapsing while keeping `--json` complete).
- Inline Markdown authoring extensions: bare-URL/email autolinks (`linkify`), `==mark==`, `~sub~`, `^sup^` (`inline_extras`), ~175 built-in emoji shortcodes (`emoji` in `emoji_data.py`), definition lists (`<dl><dt><dd>`), custom heading IDs `{#custom-id}` with upfront reservation and `MD2S013` duplicate-ID diagnostics, standalone `[TOC]` / fallback `[[toc]]` inline contents (`toc_marker`, `toc_depth`), and rich code-fence metadata (`title`, `{lines}`, `hl_lines`, `showLineNumbers`, `linenums`) with non-copied line numbers (`docs/markdown-extensions.md`).
- Rendered GFM strikethrough (`~~…~~`) as `<del>` for CommonMark/GFM manifest parity.
- Block authoring extensions in `ext_blocks.py`: MkDocs admonitions (`!!!`, `???`, `???+`, `inline`/`end` modifiers, empty titles), VitePress containers (`::: type`, `details`, `v-pre`/`raw`, `code-group`), unified `.callout` styling with `data-callout` hooks, `MD2S015` warnings on unterminated containers and nesting limit overflow, and accessible content tabs (`=== "Label"`) with `ArrowLeft`/`ArrowRight`/`Home`/`End` navigation, cross-group sync, `localStorage["md2site-tabs"]` persistence, no-JS stacked fallback, and print expansion.
- TeX math authoring in `ext_math.py`: Pandoc-style `$…$`, `$$…$$`, `\(...\)`, `\[…\]`, and ```` ```math ```` fenced blocks with table-cell `|` pipe protection, `math.max_length` (`4000` default) emitting `MD2S014` and falling back to literal text, `math.macros` forwarding, and conditional offline rendering via vendored KaTeX `0.19.1` (`output: "mathml"`, batched loading, monospace no-JS fallback, emitted only when needed).
- Site & page metadata in `site_files.py`: configurable `site_url`, BCP-47 `lang` (with per-page front-matter override and automatic RTL `dir="rtl"`), `favicon` (emoji/ZWJ inline SVG data URI, copied local file with MIME type, or external URL), `description` (front matter → first paragraph after H1 truncated at 160 chars → site fallback), `social_image` / page `image`, `canonical`, `noindex`, Open Graph & Twitter Card tags, `generator` meta, and Markdown `<img>` `width`/`height` header inspection plus `loading="lazy" decoding="async"` on 2nd+ images.
- Publishing & root site files: `404.html` (full-chrome `site_url`-rooted when deployed, minimal self-contained offline fallback when `site_url` is unset), XML `sitemap.xml` (respecting `date`/`updated` and excluding drafts/`noindex`/`404.html`), auto-generated `robots.txt` (deferring to user-provided `docs/robots.txt`), `.nojekyll` toggle (`nojekyll: true` default), root passthrough copying (`CNAME`, `favicon.ico`, `_headers`, `_redirects`, `humans.txt`, `ads.txt`, `.well-known/**`), and `docs/publishing.md`.
- Single-source-of-truth diagnostics catalog in `diagnostics_catalog.py` (`MD2S001`–`MD2S015`), generated `docs/diagnostics.md` + synced `README.md` / `SKILL.md` tables, `md2site explain [CODE|--list] [--json]`, and `docs/schema/check-output.schema.json` (JSON Schema draft 2020-12 preserving `"version": 1`).
- High-confidence patch suggestions (`md2site check --suggest-patch`) and atomic BOM/CRLF-preserving auto-fix (`md2site fix [--write] [--force] [--json]`) in `patches.py` (capped at `500` patches per run, skipping code fences and ambiguous/low-confidence candidates, and guarding dirty git trees unless `--force`), plus `md2site explain` & patch hints in `md2site hook`.
- Agent-readable `llms.txt`, optional `llms-full.txt` (`llms.full: "auto"` under `llms.max_full_bytes: 2000000`), and front-matter-stripped `<page>.md` copies with `.md` link rewriting in `llms.py`, plus refreshed `skill/SKILL.md` and `docs/agents.md`.
- Internal page link graph builder (`graph.py`) and `md2site graph [PATH] [--orphans] [--dead-ends] [--top N] [--json] [--dot]` reporting nodes, edges, non-home orphans, dead ends, and top-linked pages.
- Reader polish & metadata features (`docs/reading-features.md`): bounded article **Backlinks** panel (`backlinks: true`, 20 inline + `<details>`), `edit_url` / `remote_repo_url`-derived Edit links (with `edit: false` opt-out), single-pass streaming `git_dates` (`git log`, feeding article `<time>` and `sitemap.xml` `<lastmod>`), static `tags/index.html` + `tags/<slug>.html` generation with `MD2S008` slug-collision warnings and footer `.tag-chip` links, native `<dialog>` image lightbox (`lightbox: true`, `.no-lightbox` opt-out), `/` search shortcut + tag chips in results, and heading `#` copy-URL announcements.

### Fixed

- Detect Unicode NFC/NFD filename normalization collisions (e.g., `café.md` vs `cafe\u0301.md`) in `assign_out_rels()` and emit `MD2S008` instead of risking silent overwrites on macOS/APFS.
- Forward directory `created`, `deleted`, and `moved` filesystem events in `_WatchdogHandler` (`src/md2site/watcher.py`) so folder renames and removals trigger watcher rebuilds cleanly.
- Cache `SiteIndex`, `RenderSession`, and `page_by_src` inside `WatchSession` and resolve probe tokens cleanly so single-page incremental rebuilds at 1,000 pages complete in <= 150 ms.
- Adjusted light-mode callout (`#15803d` tip, `#b45309` warning, `#b91c1c` caution/`--broken-color`) and dark-mode `.skip-link` foreground tokens in `md2site.css` so all default palette pairs clear WCAG 2.1 AA (`>= 4.5:1`), verified in `tests/test_theme_contrast.py`.
- Reject query strings, fragments, and embedded `user:pass@` credentials in `site_url` validation (`src/md2site/config.py`), and refuse `md2site fix --write` cleanly with exit `2` on read-only target files (`src/md2site/patches.py`).

### Performance

- Precomputed O(1) string-keyed lookup tables (`CleanLinkTables`) built once per site index (`by_out_path`, `by_clean_file`, `dir_index_map`, and scan file/directory sets), eliminating per-link `pathlib.Path.relative_to()` and filesystem probes for intra-docs links.
- Eliminated O(N^2) bottlenecks across 8,000-page scaling and adversarial stress cases (`4,000` pages dropped from `~67 s` / `~465 KB` HTML per page to `7.89 s` / `19.2 KB` per page; `8,000` pages builds in `15.81 s` with `137.1 MB` peak RSS): trigram suggestion shortlister (`links10k_tree3k`), memoized wikilink/embed resolution (`wikilink_ambig`), O(N) level-indexed tasklists and unclosed bracket/wikilink memoization (`tasklist10k`, `brackets200k`, `wikiopen50k`, `embedopen30k`), single-read/scan page body reuse & bounded front matter (`fm_unclosed5mb`), `@dataclass(slots=True)` + streaming `--json` diagnostics (`diag_flood_100k`), string-cached URL prefix resolution (`paths.py`), shared Jinja `RenderSession` template context, and lazy CLI subcommand imports.

### Migration Notes

- Default `link_style` changed from strict `.md`-only matching to `"auto"` (extensionless, clean directory, and `.html`/`.htm` links resolve automatically). Set `"link_style": "strict"` in `md2site.config.json` to preserve v0.2 behavior.
- Ambiguous extensionless links where both `foo.md` and `foo/index.md` exist now emit warning `MD2S012` (resolving to `foo.md`).
- Sites above `150` pages automatically switch to windowed navigation (`nav_mode: "auto"`), keeping per-page HTML size bounded and writing lazy sidebar data to `assets/nav-data.js`. Set `"nav_mode": "full"` to render the complete sidebar tree inline.
- Search indexes exceeding `400,000` bytes automatically shard into `assets/search-index-meta.js` + `assets/search-body-N.js`; custom static file scripts no longer need changes because `assets/search.js` handles both modes transparently.
- Inline/block authoring syntax (`$...$` TeX math, `!!!` admonitions, `:::` containers, `===` tabs, `==mark==`, `~sub~`, `^sup^`, `:emoji:` shortcodes, bare autolinks, `llms.txt`, `tags/`, `backlinks`, `lightbox`, `.nojekyll`) is enabled by default. Any group can be disabled in `md2site.config.json` (`docs/configuration.md`). `git_dates` defaults to `false` to avoid shelling out to `git` during fast local builds unless explicitly enabled.

### Known Limitations

- Single-directory flat sites with `10,000+` sibling pages remain ~437 KB on the root `index.html` under windowed nav (tracked in `docs/TODO.md` as a P2 follow-up).
- Upstream generated plugin config anchors (such as PyMdown `plugins/*.md#config.*`) and nested YAML front-matter lists/comments in third-party corpora still emit `MD2S005` / `MD2S009` warnings.
- Headless Playwright browser smoke tests (`tests/stress/test_browser_smoke.py`) require optional `[browser]` Playwright + Chromium installation and were not run in CI containers without browser binaries.


## [0.2.0] - 2026-12-05

### Added

- Optional explicit `"nav"` ordering and hierarchy override in `md2site.config.json` (leaf paths, `"dir/"` auto-expansion sections, custom labels, grouped sections, and `MD2S001` diagnostics for missing nav targets; unlisted pages stay built and searchable).
- Exact 1-based inline source line numbers for diagnostics (`MD2S001`–`MD2S007`, `MD2S010`, `MD2S011`) across multi-line paragraphs, lists, GFM tables, GitHub callouts, and YAML front-matter offsets.
- Code highlighting size bound (`max_highlight_bytes`, default `262144` / 256 KiB, `0` disables) with clean `<pre><code>` fallback on oversized fences.
- Optional deterministic search index byte budget (`search.max_index_bytes`, default `0` unlimited) that trims page body snippets fairly before headings/entries.
- Diagnostic `MD2S011` and graceful fallback when `output_dir` / `--out` cannot reach `repo_root` across drives/filesystems (preferring `remote_repo_url` when set, otherwise `file:///` URI with once-per-build `MD2S011`).

### Fixed

- Preserved `?query` parameters (while keeping percent-encoded literal `?` filenames like `why%3F.md`) across local `.md` links, doc assets, images, and `repo_file` links (`relative`, `remote`, `auto`).
- Optimized block-level map shifting, linkless inline-token traversal, and large fence rendering (~33x speedup on 1 MB JSON fences; ~39% faster on 5 MB prose pages).
- Atomic output file writes (`write_if_changed` via sibling temp file + `os.replace`) so interrupted or concurrent builds never leave half-written HTML/CSS/JS files.

### Known Limitations

- The client-side `assets/search-index.js` index scales linearly unless bounded with `search.max_index_bytes`.
- `source_link_mode: "relative"` on cross-machine deployments assumes `_site/` stays inside the repository checkout (use `--mode remote` when hosting externally).
- No third-party plugin system (intentional non-goal).

## [0.1.0] - 2026-12-05

### Added

- Zero-config Markdown-to-HTML static site compiler (`md2site build`, `md2site watch`, `md2site check`, `md2site init`, `md2site hook`).
- Works cleanly from `file://` as well as HTTP hosts (`relative` URLs everywhere, no `fetch()`, no ES modules, no `<base>`, explicit `index.html` targets, system fonts only).
- Two-pass build pipeline (`scan -> parse -> index -> resolve -> render -> emit`) with SHA-256 hash-skipping incremental writes and deterministic output.
- Full-fidelity GFM rendering via `markdown-it-py`: tables, task lists, footnotes, GitHub alerts (`[!NOTE]`, `[!TIP]`, `[!IMPORTANT]`, `[!WARNING]`, `[!CAUTION]`), heading anchors, build-time Pygments syntax highlighting with copy buttons, and front matter (`---` / `+++`).
- Intelligent link and reference resolution: relative and root-relative `.md` links, directory `index.md`/`README.md` resolution, `[[Wikilinks]]` and `![[embeds]]` with nearest-match tie-breaking, heading `#anchor` validation, case-mismatch detection (`MD2S006`), repo source-file linking (`relative`, `editor`, `remote`, `auto`), and opt-in inline-code path autolinking.
- Structured compiler diagnostics (`MD2S001`–`MD2S010`) with machine-readable `md2site check --json` and `--strict` gate.
- Responsive reader UI with flicker-free light/dark toggle, configurable CSS tokens, reading-time metadata, collapsible mobile navigation drawer, right-hand TOC spy, prev/next links, and print stylesheet.
- Offline client-side search (`Ctrl`/`Cmd+K`) powered by `assets/search-index.js` loaded lazily on demand, with vendored offline Mermaid (`mermaid@12.3.0`) included only on pages containing diagrams.
- Agent integration: `md2site init --with-skill` (`SKILL.md`), `md2site hook` post-edit stdin validator, `md2site check --json`, and live-reloading `md2site watch` server with SSE.
- Dogfooded project documentation under `docs/` and automated CI/release/Pages workflows.
