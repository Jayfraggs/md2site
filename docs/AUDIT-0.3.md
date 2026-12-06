---
title: Final Audit (v0.3.0)
order: 13
---

# md2site v0.3.0 — Final Audit & Release Sign-Off

**Verdict: GO** (all core unit/integration tests, `--stress-profile full`, Hypothesis `nightly`, real-world OSS corpora, fresh-venv wheel verification, and `docs --strict` checks pass cleanly on `main`; optional desktop browser `file://` visual verification, demo-video asset offloading, and PyPI publish variable activation remain explicit owner checks below).

- **Release target:** `v0.3.0` (`md2site-cli 0.3.0`)
- **Audit date:** `2026-12-06`
- **Audit environment:** `Linux devbox 6.18.65 #1-NixOS x86_64`, `2 vCPU` (`Intel Xeon @ 2.30GHz`), `7.8 GiB RAM`, `Python 3.12.16`

---

## 1. v0.3 Scope & PRD Traceability Matrix

| Area | Implemented Behavior / Surface | Verification Evidence |
|---|---|---|
| Clean URLs & link styles | `link_style: "auto"` (default) vs `"strict"`; extensionless, trailing-slash dir index, `.html`/`.htm`, dotted paths, protocol-relative (`//cdn/x`), `javascript:`/`data:` ignore, top `#` anchor | `tests/test_links_and_diagnostics.py`, `tests/test_fixture_manifests.py`, `vitepress_links` (`build` rc `0`) |
| Ambiguity diagnostic | `MD2S012` warning emitted once per page + target when both `P.md` and `P/index.md` exist (`P.md` wins) | `md2site explain MD2S012`, `tests/test_links_and_diagnostics.py` |
| Windowed navigation | `nav_mode` (`"auto"` / `"full"` / `"windowed"`), `nav_window_threshold: 150`, `nav_sibling_limit: 50`, synthetic directory `index.html`, lazy `assets/nav-tree.js` + `assets/nav-data.js` (`file://` safe) | `scale_4000` (`19.2 KB` mean HTML/page), `flat10k` (`8,952 B` inner page) |
| Search scaling | `search.shard_threshold_bytes: 400000` splits `assets/search-index-meta.js` + ~200 KB `assets/search-body-N.js` JS shards loaded on modal open | `tests/test_search.py`, `scale_8000` (`15.81s` total build) |
| Bounds & terminal hygiene | `max_front_matter_bytes: 262144`, `max_highlight_bytes: 262144`, `max_diagnostics_shown: 200` with per-page repeat collapsing while `--json` stays complete | `fm_unclosed5mb` (`0.43s`), `diag_flood_100k` (`20.87s`) |
| Inline authoring extensions | GFM `<del>`, bare-URL `linkify`, `==mark==`/`~sub~`/`^sup^` (`inline_extras`), ~175 built-in `:emoji:` shortcodes, definition lists, `{#custom-id}` + `MD2S013`, `[TOC]`/`[[toc]]` (`toc_marker`, `toc_depth`), rich fence metadata + non-copied line numbers | `tests/test_ext_inline.py`, `docs/markdown-extensions.md` |
| Block authoring extensions | MkDocs `!!!`/`???`/`???+` admonitions, VitePress `:::` containers (`details`, `raw`, `code-group`), unified `.callout[data-callout]`, `=== "Tab"` accessible keyboard nav + `localStorage["md2site-tabs"]`, `MD2S015` bounds/unclosed guard | `tests/test_ext_blocks.py`, `mkdocs_syntax` (`0` syntax leaks) |
| TeX math (`ext_math.py`) | `$…$`, `$$…$$`, `\(...\)`, `\[…\]`, ```` ```math ```` blocks, table-cell `|` guard, `math.max_length: 4000` (`MD2S014`), `math.macros`, vendored KaTeX `0.19.1` (`output: "mathml"`) emitted only on pages containing math | `tests/test_ext_math.py`, zero-config wheel check (`katex.min.js` omitted on plain pages) |
| Site & page metadata | `site_url` (rejects query/fragment/`user:pass@`), BCP-47 `lang` + auto RTL `dir="rtl"`, `favicon`, `description`, `social_image`/`image`, `canonical`, `noindex`, Open Graph/Twitter tags, `<img>` dimensions + lazy loading | `tests/test_site_metadata.py`, `23c6d39` hardening |
| Publishing files | `404.html`, `sitemap.xml`, `robots.txt` (deferring to user `docs/robots.txt`), `nojekyll: true` (`.nojekyll`), root passthrough (`CNAME`, `.well-known/**`, `_headers`, `_redirects`, etc.) | `tests/test_publishing_files.py`, `docs/publishing.md` |
| Agent ergonomics & diagnostics | `diagnostics_catalog.py` (`MD2S001`–`MD2S015`), `md2site explain`, JSON Schema v1 (`check-output.schema.json`), `check --suggest-patch`, `md2site fix [--write] [--force] [--json]` (atomic, read-only & dirty-git guarded), `llms.txt`/`llms-full.txt`/`<page>.md`, `SKILL.md` | `tests/test_diagnostics_catalog.py`, `tests/test_patches_and_fix.py`, `tests/test_llms.py`, `tests/test_cli_hook.py` |
| Link graph & reader polish | `md2site graph [PATH] [--orphans] [--dead-ends] [--top N] [--json] [--dot]`, Backlinks panel (`backlinks: true`), `edit_url`/Edit link, streaming `git_dates` (`false` default), `tags/index.html` + `tags/<slug>.html`, `<dialog>` lightbox (`lightbox: true`), `/` search shortcut, `#` copy announce, WCAG AA contrast audit | `tests/test_graph.py`, `tests/test_reading_features.py`, `tests/test_theme_contrast.py` |
| Hard principles (`PRD §4`) | Zero `<script>` `fetch(`, zero `type="module"`, zero `<base>`, zero runtime network requests, deterministic sorted outputs, strict 5 runtime dependencies | Fresh-venv `DOCS`/`MKDOCS` HTML scan (`fetch=0`, `module=0`, `base=0`), `pip show md2site-cli` |

---

## 2. Verification Results (`v0.3.0`)

### 2.1 Core Unit & Integration Suite

- `.venv/bin/ruff format --check .` & `.venv/bin/ruff check .`: clean.
- `.venv/bin/pytest -q`: **`442 passed, 132 deselected`** (stress, realworld, and browser suites deselected by default `addopts`).
- `.venv/bin/md2site build docs --strict`: clean zero warnings/errors.

### 2.2 Full Stress Suite (`--stress-profile full`)

Run command: `.venv/bin/pytest -m stress --stress-profile full -vv` (recorded on commit `7f0d232`):

- **Result:** **`128 passed, 1 skipped, 445 deselected in 268.51s (0:04:28)`**
- **Skipped case (1):** `test_adversarial_inputs.py::...Windows reserved names` — skipped explicitly on POSIX (`"Windows reserved names test runs only on Windows"`).
- **Baseline check:** `test_no_regression_against_baseline` **PASSED**.

| Case | Measured Time | Peak RSS / Out | Budget | Headroom |
|---|---:|---:|---:|---:|
| `anchor_storm_10k` | `4.34 s` | `99.8 MB` | `<= 8.0 s` | `45.8%` |
| `asset_heavy_100` | `0.52 s` | `26.2 MB` | `<= 6.0 s` | `91.3%` |
| `block_markers50k` | `3.71 s` | `151.2 MB` | `<= 5.0 s` | `25.8%` |
| `bom_crlf` | `0.39 s` | `25.6 MB` | `<= 3.0 s` | `87.0%` |
| `bq_depth3000` | `0.41 s` | `25.6 MB` | `<= 3.0 s` | `86.3%` |
| `brackets200k` | `1.96 s` | `28.8 MB` | `<= 3.0 s` | `34.7%` |
| `caret100k` | `1.05 s` | `26.4 MB` | `<= 3.0 s` | `65.0%` |
| `colon100k` | `1.14 s` | `26.4 MB` | `<= 3.0 s` | `62.0%` |
| `customid_open50k` | `1.02 s` | `26.4 MB` | `<= 3.0 s` | `66.0%` |
| `deep_40` | `0.52 s` | `27.2 MB` | `<= 5.0 s` | `89.6%` |
| `diag_flood_100k` | `20.87 s` | `352.0 MB` | `<= 22.0 s` | **`5.1%`** |
| `dollar100k` | `0.42 s` | `26.1 MB` | `<= 3.0 s` | `86.0%` |
| `dupheads20k` | `1.89 s` | `83.2 MB` | `<= 5.0 s` | `62.2%` |
| `embedopen30k` | `1.09 s` | `27.3 MB` | `<= 2.0 s` | `45.5%` |
| `emph50k` | `1.24 s` | `60.1 MB` | `<= 3.0 s` | `58.7%` |
| `entity100k` | `2.19 s` | `55.1 MB` | `<= 3.0 s` | `27.0%` |
| `eq100k` | `0.42 s` | `26.2 MB` | `<= 3.0 s` | `86.0%` |
| `fence_1m_lines` | `2.38 s` | `188.2 MB` | `<= 8.0 s` | `70.3%` |
| `flat_1000` | `1.78 s` | `37.7 MB` | `<= 4.0 s` | `55.5%` |
| `flat_2000` | `3.29 s` | `50.1 MB` | `<= 6.0 s` | `45.2%` |
| `fm_keys100k` | `0.41 s` | `27.8 MB` | `<= 5.0 s` | `91.8%` |
| `fm_nested_flow` | `0.37 s` | `25.5 MB` | `<= 4.0 s` | `90.8%` |
| `fm_unclosed5mb` | `0.43 s` | `32.6 MB` | `<= 1.5 s` | `71.3%` |
| `footnotes10k` | `1.94 s` | `75.6 MB` | `<= 6.0 s` | `67.7%` |
| `html_comment_5mb` | `0.71 s` | `58.1 MB` | `<= 4.0 s` | `82.3%` |
| `invalid_utf8` | `0.30 s` | `22.2 MB` | `<= 3.0 s` | `90.0%` |
| `lines50k` | `2.29 s` | `65.6 MB` | `<= 5.0 s` | `54.2%` |
| `links10k_tree3k` | `9.34 s` | `95.0 MB` | `<= 10.0 s` | **`6.6%`** |
| `links250k_500pages` | `32.03 s` | `446.2 MB` | `<= 45.0 s` | `28.8%` |
| `links50k_para` | `5.59 s` | `113.3 MB` | `<= 10.0 s` | `44.1%` |
| `list_depth1000` | `0.70 s` | `31.3 MB` | `<= 3.0 s` | `76.7%` |
| `lt100k` | `1.09 s` | `26.8 MB` | `<= 3.0 s` | `63.7%` |
| `mermaid_2mb` | `1.04 s` | `61.8 MB` | `<= 4.0 s` | `74.0%` |
| `mixed_300` | `1.37 s` | `38.3 MB` | `<= 5.0 s` | `72.6%` |
| `nfc_nfd_twins` | `0.30 s` | `22.2 MB` | `<= 3.0 s` | `90.0%` |
| `nul_bytes` | `0.39 s` | `25.6 MB` | `<= 3.0 s` | `87.0%` |
| `oneline5mb` | `1.38 s` | `113.5 MB` | `<= 4.0 s` | `65.5%` |
| `scale_250` | `0.95 s` | `29.5 MB` RSS / `4.4 MB` Out | `<= 3.0 s` | `68.3%` |
| `scale_500` | `1.40 s` | `32.9 MB` RSS / `8.3 MB` Out | `<= 5.0 s` | `72.0%` |
| `scale_1000` | `2.39 s` | `40.3 MB` RSS / `16.8 MB` Out | `<= 2.5 s` | **`4.4%`** |
| `scale_2000` | `4.21 s` | `54.0 MB` RSS / `36.2 MB` Out | `<= 4.5 s` | **`6.4%`** |
| `scale_4000` | `7.89 s` | `81.0 MB` RSS / `75.9 MB` Out (`19.2 KB/page`) | `<= 8.5 s` | **`7.2%`** |
| `scale_8000` | `15.81 s` | `137.1 MB` RSS / `151.3 MB` Out (`19.2 KB/page`) | `<= 17.0 s` | **`7.0%`** |
| `table_tall_100k` | `13.51 s` | `520.0 MB` | `<= 24.0 s` | `43.7%` |
| `table_wide_2kx200` | `13.84 s` | `569.0 MB` | `<= 28.0 s` | `50.6%` |
| `tasklist10k` | `1.81 s` | `54.8 MB` | `<= 5.0 s` | `63.8%` |
| `ticks100k` | `0.44 s` | `25.9 MB` | `<= 3.0 s` | `85.3%` |
| `tilde100k` | `0.47 s` | `25.8 MB` | `<= 3.0 s` | `84.3%` |
| `weird_filenames` | `0.42 s` | `25.7 MB` | `<= 3.0 s` | `86.0%` |
| `wikilink_ambig` | `1.93 s` | `90.3 MB` | `<= 3.0 s` | `35.7%` |
| `wikiopen50k` | `1.18 s` | `26.9 MB` | `<= 2.0 s` | `41.0%` |

- Scaling log-log slope (`scale_slope`): `0.77 s` (`0.4 MB` RSS slope / `1.0 MB` Out slope), comfortably sub-quadratic.

### 2.3 Hypothesis Property Fuzz Suite (`nightly` profile)

Run command: `MD2SITE_HYPOTHESIS_PROFILE=nightly .venv/bin/pytest -m stress tests/stress/test_fuzz_properties.py -vv --hypothesis-show-statistics --hypothesis-seed=20261206`

- **Result:** **`10 passed in 231.29s (0:03:51)`** (`2,000` examples per property × `10` properties = `20,000` generated runs, `0` failures).

### 2.4 Real-World OSS Corpora (`-m realworld`)

Run command: `.venv/bin/pytest -m realworld -v`

| Corpus (Pinned SHA) | Pages | Time | Errors | Warnings (v0.2 / baseline -> v0.3) | Raw Syntax Leaks | Broken HTML Refs |
|---|---:|---:|---:|---|---|---|
| `vuejs/docs` (`f66b5825`) | `119` | `2.15 s` | `0` | `754` -> **`7`** (`MD2S001`: `577 -> 0`, `MD2S002`: `70 -> 0`, `MD2S004`: `1 -> 0`, `MD2S005`: `7`) | `0` across all detectors | `0` |
| `mkdocs-material` (`bcc3f287`) | `85` | `2.11 s` | `0` | **`104`** (`MD2S001: 5`, `MD2S005: 86`, `MD2S009: 13`) | `0` (`admonition=0, tab=0, container=0, attr_list=0, toc=0`) | `0` |

**Warning Root-Cause Breakdown:**

- `vuejs/docs` (`7` warnings, all `MD2S005`): intentional cross-page API/example anchors that live outside static headings in VitePress templates (`api/custom-elements.md:5 -> #definecomponent`, `guide/built-ins/{teleport,transition-group}.md -> examples/index.md#{modal,list-transition}`).
- `mkdocs-material` (`104` warnings):
  - `MD2S001` (`5`): relative links with query strings or search helper targets such as `?q=...` referencing site search actions.
  - `MD2S005` (`86`): PyMdown extension plugin configuration anchors (`plugins/*.md#config.*`) injected dynamically by MkDocs Python handlers at build time.
  - `MD2S009` (`13`): unsupported nested YAML front-matter structures/lists/comments (intentional minimal zero-dep FM subset in `frontmatter.py`).

---

## 3. Fresh-Environment Wheel & CLI Verification

Built via `.venv/bin/python -m build` and installed into a clean isolated `python3 -m venv` containing zero project extras:

- **Wheel:** `md2site_cli-0.3.0-py3-none-any.whl` = **`1,833,119` bytes** (`+160,685` bytes / `+9.6%` over `0.2.0`'s `1,672,434` bytes, reflecting vendored `katex.min.js` `273,081` bytes plus new v0.3 modules and templates).
- **Sdist:** `md2site_cli-0.3.0.tar.gz` = **`9,104,254` bytes** (up from `2,560,721` bytes in `0.2.0`, primarily because `docs/assets/gemini_generated_video_501f8495.mp4` (`7,419,812` bytes) is tracked under `docs/assets/`).
- **Wheel contents (`60` entries):** verified inclusion of `md2site/templates/` (`9` files), `md2site/static/` (`9` files including `static/vendor/mermaid.min.js` and `static/vendor/katex.min.js`), `md2site/skill/SKILL.md`, and `md2site_cli-0.3.0.dist-info/licenses/THIRD_PARTY_LICENSES.md`.
- **Runtime dependency audit (`pip show md2site-cli`):** strictly the 5 allowed runtime dependencies: `jinja2`, `markdown-it-py`, `mdit-py-plugins`, `pygments`, `watchdog`.
- **Isolated CLI checks (`md2site 0.3.0`):**
  - Zero-config build on `$E=mc^2$` + plain page: exited `0`; emitted `assets/vendor/katex.min.js` only in `index.html` and omitted it from `guide.html`.
  - `tests/fixtures/vitepress_links`: `md2site build` exited `0`; `md2site check --json --suggest-patch` returned `version: 1` with `20` structured diagnostics (exit `1`).
  - `md2site explain MD2S012`: returned concise cause/fix entry.
  - `md2site watch`: served `/index.html`, streamed `: connected` and `event: reload` on `/__md2site/events` after editing `guide.md`, and immediately served the updated page body.
  - HTML/Principle scan over built `docs/` (`19` HTML files) and `tests/fixtures/mkdocs_syntax` (`16` HTML files): `0` `<script>` `fetch(` calls, `0` `type="module"`, `0` `<base>`, `0` `llms.txt`/`.nojekyll`/`404.html` omissions.

---

## 4. Adversarial & Security Hardening Pass

1. **Nested hostile Markdown + malformed front matter + RTL/ZWJ/NUL:** built cleanly without crashes (`MD2S009` on line `1`, `MD2S013` on line `19`).
2. **Flat `10,000`-page directory under windowed nav:** completed in `19.27 s`; inner page HTML stayed bounded at `8,952` bytes, while the root `index.html` reached `437,197` bytes due to listing all top-level sibling links (logged in `docs/TODO.md` as P2 directory pagination for v0.4).
3. **`llms` `20.4 MB` corpus:** completed in `3.07 s`; generated `llms.txt` (`True`) and respected `llms.max_full_bytes` by suppressing oversized `llms-full.txt` (`False`).
4. **Hardening fixes landed during audit (`23c6d39`):**
   - Rejected query strings, fragments, and embedded `user:pass@` credentials in `site_url` (`src/md2site/config.py`).
   - Refused `md2site fix --write` cleanly with exit code `2` on read-only target files (`src/md2site/patches.py`, `src/md2site/cli.py`).

---

## 5. Repo Hygiene & Asset Footprint Notes

- No `_site/`, `.venv/`, `dist/`, `.hypothesis/`, or `*.egg-info` directories are tracked or committed.
- `git grep -nE '/Users/|/home/|C:\\\\Users' -- src/ docs/ README.md` reports zero host path leaks in `src/` or `README.md` (matches in `docs/` are intentional specification examples only).
- **Large asset (`docs/assets/gemini_generated_video_501f8495.mp4`, `7,419,812` bytes / `6.6 MiB` disk):** accounts for the ~6.6 MB jump in `tar.gz` sdist size. Rather than rewriting git history, plan to move this video to a GitHub Release asset and link it from `README.md` (listed under owner action items).

---

## 6. Top 3 Release Risks

1. **Six `--stress-profile full` benchmarks sit within 5–7% of budget ceiling (`scale_1000` at `95.6%`, `diag_flood_100k` at `94.9%`, `scale_2000` at `93.6%`, `links10k_tree3k` at `93.4%`, `scale_8000` at `93.0%`, `scale_4000` at `92.8%`)** — noisy shared GitHub Actions runners can flake without code regressions unless CI headroom is monitored.
2. **Flat single-directory `10,000+` page sites emit ~437 KB on root `index.html`** — bounded for nested docs, but unpaginated single-directory sibling trees remain tracked as P2 in `docs/TODO.md`.
3. **Desktop browser GUI & `tests/stress/test_browser_smoke.py` (`-m browser`) could not run in this headless CLI container** — runtime interactive checks (`file://` search modal shard loading, `<dialog>` lightbox, tabs keyboard switching, KaTeX MathML visual layout) were verified via unit tests and static/watch HTTP checks rather than Chromium/Firefox GUI rendering.

---

## 7. Manual `file://` Checklist Status

| Check | Status | Notes |
|---|---|---|
| Offline HTML/JS (`fetch`, `type="module"`, `<base>`) | Automated Pass | Verified on `docs` and `mkdocs_syntax` builds |
| Live-reload SSE (`md2site watch` edit -> reload) | Automated Pass | Verified against installed wheel CLI |
| Conditional vendored KaTeX & Mermaid emission | Automated Pass | Omitted on pages without math/diagrams |
| Desktop Chromium & Firefox `file://` visual sweep (search modal shards, tabs keyboard nav, `<dialog>` lightbox, RTL + mobile drawer) | **Needs Jay** | Run Playwright `-m browser` or open `docs/_site/index.html` locally via `file://` |
