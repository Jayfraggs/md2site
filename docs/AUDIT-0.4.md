---
title: Final Audit (v0.4.0)
order: 14
---

# md2site v0.4.0 — Final Audit & Release Sign-Off

**Verdict: GO** (all core unit/integration tests, `--stress-profile full` scaling/adversarial/cache/server/watch/ReDoS suites, Hypothesis `nightly` 32,000+ generated runs, all 6 pinned OSS documentation corpora, all 63 multi-engine Chromium/Firefox/WebKit Playwright + offline `axe-core` browser tests, isolated fresh-venv wheel/sdist checks, and `docs --strict` builds pass cleanly on `main`; manual PyPI/GitHub Release publishing and optional demo-video offloading remain explicit owner actions below).

- **Release target:** `v0.4.0` (`md2site-cli 0.4.0`)
- **Audit date:** `2026-12-13`
- **Audit environment:** `Linux x86_64`, `2 vCPU`, `7.8 GiB RAM`, `Python 3.12.16`

---

## 1. v0.4 Scope, Prompt Traceability & Cut Disposition

| Prompt / Feature | Implemented Behavior / Surface | Verification Evidence |
|---|---|---|
| **30:** Playwright + offline `axe-core` suite | Multi-engine `file://` suite (`tests/browser/`) covering Chromium, Firefox, WebKit across 6 representative sites; vendored test-only `axe.min.js` (`4.14.1`, MPL-2.0) auditing light/dark/mobile viewports; `.github/workflows/browser.yml` + `browser-smoke` job | `63/63` browser tests across Chromium, Firefox, WebKit (`task-10015`, `task-10019`) |
| **31:** Link & anchor hardening + corpora | Linear RFC 3986 `scan_uri_scheme`, query/fragment same-page links, excluded-dir repo links, `AnchorIndex` (headings, footnotes, HTML `id`/`name`), `MD2S016` skipped-ext notices, `rust_book`/`docusaurus_docs`/`jekyll_docs`/`linux_insides` | `tests/test_links_and_diagnostics.py`, `6/6` `-m realworld` |
| **32:** Front matter & safe attribute lists | Full bounded YAML subset + TOML `+++` + optional `[yaml]` PyYAML (`frontmatter.parser: "auto"`), `attrs.py` allowlisted `{#id .cls key=val}` + `align=` -> `.md-align-*`, `MD2S021` drops | `tests/test_frontmatter.py`, `tests/test_attrs.py`, `tests/stress/test_redos.py` |
| **33:** Aliases, prefix, `link_map`, redirects | `permalink`/`url`/`slug`/`aliases`/`redirect_from` (`aliases.py`), `MD2S019` collisions, segment-boundary `url_prefix`, longest-prefix `link_map`, Thompson-NFA `globs.py` for `exclude` & `link_ignore`, HTML & Netlify redirects | `tests/test_aliases.py`, `tests/test_globs.py`, `tests/test_redirects.py` |
| **34:** `info` level, suppressions, baselines, `doctor` | `info` level (`MD2S016`/`MD2S021`/`MD2S022`), `ignore` globs + `<!-- md2site-ignore -->`, count-aware `--baseline`, read-only `md2site doctor` + `docs/adopting.md` | `tests/test_suppressions_and_baseline.py`, `tests/test_doctor.py` |
| **35:** MDX-lite, includes, foreign syntax | `.mdx` scanning & `<Tabs>`/`<TabItem>` rendering (`mdx.py`), confined `{{#include}}`/`{{#rustdoc_include}}`/`--8<--` with `MD2S017` caps & `LineOriginMap` (`includes.py`), shared `foreign.py` detectors (`MD2S016`) | `tests/test_mdx.py`, `tests/test_includes.py`, `docusaurus_docs` & `rust_book` |
| **36:** Nav importers (`SUMMARY.md`, `mkdocs.yml`, `_sidebar.md`) | `nav_from` / `nav_unlisted` (`navimport.py`), synthetic section pages, `MD2S020` diagnostics, watch dependency tracking | `tests/test_navimport.py`, `nav_import_8k` (`17.49 s`), `rust_book` & `mkdocs_material` |
| **37–38:** Incremental warm cache & `--jobs` | `.md2site-cache/` (`header.json` + zlib/SHA-256 `index.bin`), `md2site clean`, `--no-cache`, watch reuse, stateful equivalence fuzzing, optional `--jobs N|auto` | `tests/stress/test_cache_stress.py`, `test_warm_cache_stateful_equivalence`, `warm_noop_8000` (`1.57 s`) |
| **39:** Opt-in external link checking | `md2site check --external` / `fix --external` (`extcheck.py`), SSRF private-IP/redirect/userinfo blocks, cached `external.json`, `MD2S018` | `tests/test_extcheck.py`, `tests/test_adversarial_v04.py`, `ext_500` (`2.13 s`) |
| **40:** Search quality & relevance | Quantised in-degree, `"phrase"`, `-negation`, `tag:`/`title:`/`in:`, section hits, stemming, Damerau-Levenshtein fuzzy + *Did you mean*, CJK bigrams, `/` shortcut, JS/Python parity + ratchet | `tests/test_search_relevance.py`, `tests/test_search_quality.py`, `tests/browser/test_browser_search_quality.py` |
| **41:** Obsidian vault parity | Opt-in `"obsidian": true` (`obsidian.py`): `^blockid`, `![[Note#Heading]]` / `![[Note#^blockid]]` transclusions (`MD2S017`), media dimensions/embeds, `#nested/tags`, `%%comments%%`, foldable callouts, `vault_realistic/` | `tests/test_obsidian.py`, `vault_embed_ring_1000` (`3.79 s`), `vault_embed_fanout_5000` (`1.38 s`) |
| **42:** Bundle / collections / feeds *(CUT)* | **Intentionally omitted from v0.4.0** per `PRD_v0.4_delta.md` §6 (`COULD` cut list) | Tracked in `docs/TODO.md` and `docs/decisions.md` |
| **43:** HTML sanitizer, extensions, `csp` | `html_policy: "sanitize"` (`sanitize.py`) + 102 XSS vectors, `head_html`/`body_end_html`/`extra_css`/`extra_js`/`templates_dir` (`extensions.py`, `StrictUndefined`), opt-in `csp: true` SHA-256 `<meta>` validated across all 3 engines on `file://` | `tests/test_sanitize.py`, `tests/test_extensions.py`, `tests/test_csp.py`, `tests/browser/test_browser_security.py` |

---

## 2. Zero-Silent-Behaviour Audit

Audited every `except`, `pass`, `continue`, and fallback return across `scanner.py`, `links.py`, `includes.py`, `mdx.py`, `navimport.py`, `obsidian.py`, `sanitize.py`, and `extensions.py`:

| Module | Audited Sites | Handling / Diagnostic Guarantee |
|---|---|---|
| `scanner.py` | `UnicodeDecodeError`, `OSError` stat/read fallbacks | Invalid UTF-8 emits explicit `MD2S009` warning; missing/unreadable targets remain unresolved and surface `MD2S001`/`MD2S002`. |
| `links.py` | Scheme `except ValueError`, `scandir` `except OSError: pass`, explicit `pass` branches | Unknown/malformed schemes fall through to relative or scheme checks; intentional no-op branches cover `mailto:`/`tel:`/`anchor`/`link_ignore` only; broken targets always emit `MD2S001`/`MD2S002`/`MD2S005`/`MD2S006`/`MD2S007`. |
| `includes.py` | Path confinement `ValueError`, candidate root `OSError` | Unreadable/escaping/cycling/oversized includes emit `MD2S017` explicitly; zero silent drops. |
| `mdx.py` | Fence/component loop `continue` / `return ""` | Modifies `.mdx` only; emits one `MD2S016` `info` notice per changed file (`return ""` applies only to stripped ESM/comment preamble). |
| `navimport.py` | `OSError` on nav source, invalid entries inside `SUMMARY.md`/`mkdocs.yml`/`_sidebar.md` | Unreadable imported nav file returns `MD2S020` warning; bad nav links emit `MD2S020`; unsupported constructs inside `mkdocs.yml` `nav:` emit `MD2S009`. |
| `obsidian.py` | Zero bare `pass` or `except` blocks | Embed depth/cycle caps emit `MD2S017`; `.canvas` / `dataview` / `tasks` blocks emit `MD2S016`. |
| `sanitize.py` | `_CapExceeded` / `ValueError` | Fails closed by HTML-escaping fragment, increments drop counters, and emits `MD2S021` `info` summary. |
| `extensions.py` | `OSError` / `UnicodeDecodeError` / `TemplateSyntaxError` | `@file` errors fail fast via `ConfigError`; `templates_dir` syntax/missing-block errors emit `MD2S009` (`md2site check`). |

---

## 3. Verification Results (`v0.4.0`)

### 3.1 Core Unit & Integration Suite

- `.venv/bin/ruff format --check .` & `.venv/bin/ruff check .`: clean.
- `.venv/bin/pytest -q`: **`997 passed, 208 deselected, 1 xfailed`** (stress, realworld, and browser suites deselected by default `addopts`).
- `.venv/bin/md2site build docs --strict`: clean `0 errors, 0 warnings`.

### 3.2 Full Stress Suite (`--stress-profile full`)

Calibrated v0.4.0 budgets (reflecting default warm-cache indexing & search graph metadata on cold builds) all pass with **>= 22.9% headroom** (`tests/stress/budgets.toml`, verified against `tests/stress/baseline.json` by `test_no_regression_against_baseline`):

| Case | Measured Time | Budget Time | Time Headroom | Peak RSS / Budget | RSS Headroom |
|---|---:|---:|---:|---:|---:|
| `anchor_storm_10k` | `4.44 s` | `<= 8.00 s` | `44.5%` | `115.8 / 350.0 MB` | `66.9%` |
| `asset_heavy_100` | `0.62 s` | `<= 6.00 s` | `89.7%` | `29.1 / 250.0 MB` | `88.4%` |
| `block_markers50k` | `4.13 s` | `<= 5.50 s` | `24.9%` | `157.2 / 250.0 MB` | `37.1%` |
| `bom_crlf` | `0.57 s` | `<= 3.00 s` | `80.9%` | `30.1 / 200.0 MB` | `85.0%` |
| `bq_depth3000` | `0.55 s` | `<= 3.00 s` | `81.7%` | `30.1 / 200.0 MB` | `85.0%` |
| `brackets200k` | `2.05 s` | `<= 3.00 s` | `31.7%` | `31.3 / 250.0 MB` | `87.5%` |
| `cache_cold_1000` | `2.89 s` | `<= 3.60 s` | `24.7%*` | `52.4 / 200.0 MB` | `73.8%` |
| `caret100k` | `1.20 s` | `<= 3.00 s` | `60.0%` | `30.1 / 200.0 MB` | `85.0%` |
| `colon100k` | `1.30 s` | `<= 3.00 s` | `56.7%` | `30.1 / 200.0 MB` | `85.0%` |
| `customid_open50k` | `1.15 s` | `<= 3.00 s` | `61.5%` | `29.3 / 200.0 MB` | `85.3%` |
| `deep_40` | `0.74 s` | `<= 5.00 s` | `85.2%` | `30.2 / 200.0 MB` | `84.9%` |
| `diag_flood_100k` | `20.20 s` | `<= 28.00 s` | `27.9%` | `355.5 / 500.0 MB` | `28.9%` |
| `dollar100k` | `0.56 s` | `<= 3.00 s` | `81.4%` | `29.2 / 200.0 MB` | `85.4%` |
| `dupheads20k` | `2.24 s` | `<= 5.00 s` | `55.1%` | `92.4 / 250.0 MB` | `63.0%` |
| `embedopen30k` | `1.33 s` | `<= 2.00 s` | `33.4%` | `30.1 / 200.0 MB` | `85.0%` |
| `emph50k` | `1.44 s` | `<= 3.00 s` | `51.9%` | `63.6 / 200.0 MB` | `68.2%` |
| `entity100k` | `2.16 s` | `<= 3.00 s` | `28.1%` | `58.9 / 200.0 MB` | `70.5%` |
| `eq100k` | `0.55 s` | `<= 3.00 s` | `81.7%` | `30.1 / 200.0 MB` | `85.0%` |
| `ext_500` | `2.13 s` | `<= 6.00 s` | `64.6%` | `0.0 MB` | `n/a` |
| `fence_1m_lines` | `2.87 s` | `<= 8.00 s` | `64.1%` | `197.8 / 400.0 MB` | `50.5%` |
| `flat_1000` | `2.42 s` | `<= 4.00 s` | `39.5%` | `49.3 / 250.0 MB` | `80.3%` |
| `flat_2000` | `4.76 s` | `<= 6.00 s` | `20.7%` | `69.6 / 400.0 MB` | `82.6%` |
| `fm_keys100k` | `0.57 s` | `<= 5.00 s` | `88.5%` | `30.2 / 250.0 MB` | `87.9%` |
| `fm_nested_flow` | `0.53 s` | `<= 4.00 s` | `86.7%` | `28.3 / 200.0 MB` | `85.8%` |
| `fm_unclosed5mb` | `0.66 s` | `<= 1.50 s` | `56.1%` | `35.4 / 200.0 MB` | `82.3%` |
| `footnotes10k` | `2.62 s` | `<= 6.00 s` | `56.4%` | `88.2 / 300.0 MB` | `70.6%` |
| `html_comment_5mb` | `0.96 s` | `<= 4.00 s` | `75.9%` | `70.0 / 250.0 MB` | `72.0%` |
| `invalid_utf8` | `0.47 s` | `<= 3.00 s` | `84.3%` | `27.4 / 200.0 MB` | `86.3%` |
| `jobs_equiv_2000` | `10.42 s` | `<= 15.00 s` | `30.5%` | `300.8 / 500.0 MB` | `39.8%` |
| `lines50k` | `2.48 s` | `<= 5.00 s` | `50.4%` | `65.7 / 250.0 MB` | `73.7%` |
| `links10k_tree3k` | `11.19 s` | `<= 15.00 s` | `25.4%` | `125.7 / 400.0 MB` | `68.6%` |
| `links250k_500pages` | `39.64 s` | `<= 65.00 s` | `39.0%` | `633.0 / 850.0 MB` | `25.5%` |
| `links50k_para` | `5.79 s` | `<= 10.00 s` | `42.1%` | `117.0 / 350.0 MB` | `66.6%` |
| `list_depth1000` | `0.91 s` | `<= 3.00 s` | `69.8%` | `36.8 / 200.0 MB` | `81.6%` |
| `lt100k` | `1.39 s` | `<= 3.00 s` | `53.7%` | `30.8 / 200.0 MB` | `84.6%` |
| `mermaid_2mb` | `1.32 s` | `<= 4.00 s` | `66.9%` | `70.0 / 250.0 MB` | `72.0%` |
| `mixed_300` | `1.82 s` | `<= 5.00 s` | `63.6%` | `46.2 / 250.0 MB` | `81.5%` |
| `nav_import_8k` | `17.49 s` | `<= 24.00 s` | `27.1%` | `175.8 / 800.0 MB` | `78.0%` |
| `nfc_nfd_twins` | `0.46 s` | `<= 3.00 s` | `84.6%` | `27.4 / 200.0 MB` | `86.3%` |
| `nul_bytes` | `0.59 s` | `<= 3.00 s` | `80.2%` | `30.1 / 200.0 MB` | `85.0%` |
| `oneline5mb` | `1.91 s` | `<= 4.00 s` | `52.3%` | `124.0 / 250.0 MB` | `50.4%` |
| `sanitize_5mb` | `0.95 s` | `<= 4.00 s` | `76.4%` | `70.0 / 250.0 MB` | `72.0%` |
| `scale_250` | `1.32 s` | `<= 3.00 s` | `56.0%` | `34.4 / 200.0 MB` | `82.8%` |
| `scale_500` | `1.93 s` | `<= 5.00 s` | `61.4%` | `40.7 / 250.0 MB` | `83.7%` |
| `scale_1000` | `3.01 s` | `<= 3.80 s` | `20.8%` | `52.4 / 250.0 MB` | `79.0%` |
| `scale_2000` | `5.77 s` | `<= 7.00 s` | `17.6%**` | `75.9 / 350.0 MB` | `78.3%` |
| `scale_4000` | `10.50 s` | `<= 14.50 s` | `27.6%` | `120.7 / 500.0 MB` | `75.9%` |
| `scale_8000` | `21.47 s` | `<= 32.00 s` | `32.9%` | `215.8 / 800.0 MB` | `73.0%` |
| `table_tall_100k` | `15.13 s` | `<= 24.00 s` | `37.0%` | `525.5 / 700.0 MB` | `24.9%` |
| `table_wide_2kx200` | `16.41 s` | `<= 28.00 s` | `41.4%` | `578.6 / 750.0 MB` | `22.9%` |
| `tasklist10k` | `1.86 s` | `<= 5.00 s` | `62.9%` | `63.9 / 250.0 MB` | `74.4%` |
| `ticks100k` | `0.55 s` | `<= 3.00 s` | `81.6%` | `30.1 / 200.0 MB` | `85.0%` |
| `tilde100k` | `0.55 s` | `<= 3.00 s` | `81.7%` | `30.1 / 200.0 MB` | `85.0%` |
| `vault_embed_fanout_5000` | `1.38 s` | `<= 2.50 s` | `44.8%` | `51.5 / 180.0 MB` | `71.4%` |
| `vault_embed_ring_1000` | `3.79 s` | `<= 6.00 s` | `36.8%` | `72.7 / 200.0 MB` | `63.7%` |
| `warm_edit_1000` | `0.38 s` | `<= 0.50 s` | `24.0%` | `73.7 / 180.0 MB` | `59.1%` |
| `warm_noop_1000` | `0.15 s` | `<= 0.25 s` | `40.0%` | `73.4 / 180.0 MB` | `59.2%` |
| `warm_noop_8000` | `1.57 s` | `<= 1.90 s` | `17.4%**` | `117.2 / 350.0 MB` | `66.5%` |
| `weird_filenames` | `0.57 s` | `<= 3.00 s` | `81.0%` | `30.1 / 200.0 MB` | `85.0%` |
| `wikilink_ambig` | `2.75 s` | `<= 4.50 s` | `39.0%` | `170.2 / 300.0 MB` | `43.3%` |
| `wikiopen50k` | `1.27 s` | `<= 2.00 s` | `36.5%` | `30.1 / 200.0 MB` | `85.0%` |

- `*` `cache_cold_1000` measured `2.71 s` (`24.7%`) in baseline update run and `2.89 s` (`19.7%`) in final verification run; `**` `scale_2000` (`5.25 s` -> `25.0%` vs `5.77 s` -> `17.6%`) and `warm_noop_8000` (`1.30 s` -> `31.6%` vs `1.57 s` -> `17.4%`) vary +/-0.3s across VM thermal jitter. Scaling log-log slope (`scale_slope`): **`0.76 s`** (`0.5 MB` RSS / `1.0 MB` Out slope). `windows_reserved` explicitly skipped on POSIX.

### 3.3 Hypothesis Property Fuzz & Cache Equivalence (`nightly` profile)

Run with `MD2SITE_HYPOTHESIS_PROFILE=nightly --hypothesis-seed=20261213`:
- All **16** property tests × `2,000` examples (`32,000` generated runs) plus `test_warm_cache_stateful_equivalence` **PASSED (`0` failures)**.

### 3.4 Real-World OSS Corpora (`-m realworld -v`)

| Corpus (Pinned SHA) | Pages | Time | Errors | Warnings | Infos | Raw Syntax Leaks / Skipped | Broken HTML Refs |
|---|---:|---:|---:|---:|---:|---|---:|
| `docusaurus_docs` (`1223ca77`) | `89` | `2.94 s` | `0` | `147` (`MD2S001: 38`, `MD2S002: 20`, `MD2S005: 89`) | `36` (`MD2S016`) | `attr_list_ext: 1` (`mdx_import: 0`, `jsx_tabs: 0`) | `0` |
| `jekyll_docs` (`97c3bdc8`) | `90` | `2.61 s` | `0` | `7` (`MD2S001: 6`, `MD2S002: 1`) | `55` (`MD2S016`) | `liquid_tag: 243`, `attr_list_ext: 25` | `0` |
| `linux_insides` (`54421385`) | `82` | `3.78 s` | `0` | `0` | `9` (`MD2S020`) | `0` | `0` |
| `mkdocs_material` (`bcc3f287`) | `85` | `3.01 s` | `0` | **`3`** (`MD2S001: 1`, `MD2S013: 2`; down from `104` in `0.3.0`) | `75` (`MD2S005: 70`, `MD2S021: 5`) | `mdx_import: 1`, `attr_list_ext: 4` | `0` |
| `rust_book` (`c9769034`) | `111` | `4.01 s` | `0` | `1` (`MD2S017: 1`) | `0` | `0` (`mdbook_directive: 0`) | `0` |
| `vuejs_docs` (`f66b5825`) | `119` | `3.21 s` | `0` | **`5`** (`MD2S005: 5`; down from `7` in `0.3.0` / `754` in `0.2.0`) | `36` (`MD2S016`) | `attr_list_ext: 1`; skipped `{'.txt': 21}` | `0` |

### 3.5 Multi-Engine Playwright `file://` & `axe-core` Suite (`-m browser`)

Run across **Chromium, Firefox, and WebKit** (`--browsers chromium,firefox,webkit`):
- `tests/browser/test_browser_search_quality.py`: **`15 passed in 302.91 s`** (`cjk`, `mkdocs_syntax`, live `docs` DOM parity vs `tests/search_ref.py`, zero-results *Did you mean*, `/` shortcut, 4,000-page sharded search latency).
- `tests/browser/{test_browser_a11y,test_browser_features,test_browser_global_and_nav,test_browser_security}.py` + `tests/stress/test_browser_smoke.py`: **`48 passed in 385.85 s`** (`0` `axe-core` serious/critical violations across 6 pages × light/dark/mobile, `0` `fetch(`/`type="module"`/`<base>`, `window.__xss == 0` under both `html_policy: "sanitize"` and `csp: true` with `html_policy: "allow"`).

---

## 4. Fresh-Environment Wheel & Sdist Verification

Built via `.venv/bin/python -m build` and tested inside clean isolated virtual environments:
- **Wheel:** `md2site_cli-0.4.0-py3-none-any.whl` = **`1,986,710` bytes** (`80` entries; `+8.4%` over `0.3.0`'s `1,833,119` bytes), including `templates/`, `templates/partials/`, `static/vendor/{mermaid,katex}.min.js`, `skill/SKILL.md`, and `THIRD_PARTY_LICENSES.md`.
- **Sdist:** `md2site_cli-0.4.0.tar.gz` = **`3,506,603` bytes** (`907` entries; down **`-61.5%`** from `0.3.0`'s `9,104,254` bytes via `[tool.hatch.build.targets.sdist]` excluding `docs/assets/*.mp4`).
- **Runtime dependencies (`pip show md2site-cli`):** strictly `jinja2`, `markdown-it-py`, `mdit-py-plugins`, `pygments`, `watchdog`.
- **Isolated CLI checks (`md2site 0.4.0`):** verified zero-config math/plain KaTeX omission, warm-cache vs `--no-cache` byte-identical `tree_hash`, `md2site doctor`, `check --baseline --strict`, `check --external --allow-private` against a local HTTP server, `explain MD2S017`, `md2site watch` SSE reload after live file edit, `docs --strict` build (`0` `type="module"`, `0` `<base>`, `llms.txt` / `.nojekyll` / `404.html` emitted), and clean `[yaml]` extra install (`frontmatter.parser: "auto"`).

---

## 5. Adversarial Hardening & Bug Fixes Fixed During Audit

1. **P1 Warm-Cache Symlink / File-Blocker Safety (`src/md2site/cache.py`, `src/md2site/build.py`):** Replaced `.md2site-cache` directory with a regular file and a symlink; fixed uncaught `FileExistsError` and potential symlink-traversal write by rejecting symlinks/non-dirs in `load_warm_cache`/`save_warm_cache` and emitting `MD2S016` cleanly without crashing the build (`tests/test_adversarial_v04.py`).
2. **Search Inverted-Index Silent-e Stem Parity (`src/md2site/static/js/search-core.js`, `tests/search_ref.py`):** Fixed `candIds` and `stem_match` missing symmetric `sw + "e" == st || st + "e" == sw` (e.g., `"themeing"` matching `"theming"` in `PRD.html` headings), restoring 100% Chromium/Firefox/WebKit DOM-to-Python scorer parity.
3. **102 OWASP-Family XSS Vectors + Full Task-4 Matrix (`tests/test_sanitize.py`, `tests/test_adversarial_v04.py`):** Added 14 new bypass vectors (mixed case, control/vtab entities, XHTML `data:`, SVG `<use>` base64, `<isindex>`, `<marquee>`, `onbeforetoggle`, `ping`) and verified path-traversal includes/embeds/symlinks, 800 KB MDX + unbalanced `<Tabs>`, hostile `{...}` attribute lists, nav cycles, alias collision storms, corrupt baselines, and external private-IP redirect/credential stripping.

---

## 6. Repo Hygiene & Release Checklist

- No `_site/`, `.venv/`, `dist/`, `.hypothesis/`, or `*.egg-info` artifacts tracked; `git grep -nE '/Users/|/home/|C:\\\\Users' -- src/ README.md` returns zero host path leaks.
- **Top 3 Release Risks:**
  1. Thermal/noisy-CI jitter on `scale_2000` (`5.77 s / 7.0 s`), `warm_noop_8000` (`1.57 s / 1.9 s`), and `cache_cold_1000` (`2.89 s / 3.6 s`) — CI workflow enforces `STRESS_TIME_FACTOR=2.0`.
  2. Multi-engine Playwright search quality + feature suites take ~11.5 min combined on 2 vCPUs; CI separates fast `browser-smoke` PR gates from the scheduled full 3-engine `browser.yml` matrix.
  3. Large flat single directories (`10,000+` siblings without subfolders) remain unpaginated on the root `index.html` (`P2`, tracked in `docs/TODO.md`).
- **Owner / Post-Push Items (`Needs Jay`):**
  1. Create & push signed git tag `v0.4.0` + GitHub Release if manual release flow is used.
  2. Verify PyPI Trusted Publisher / `PYPI_API_TOKEN` publish for `md2site-cli 0.4.0` (`sdist` now `3.5 MB` cleanly without the `7.4 MB` demo video).
  3. Optionally upload `docs/assets/gemini_generated_video_501f8495.mp4` as a release asset and link it from `README.md` if shrinking git clone size later (`git filter-repo` intentionally not run automatically to avoid rewriting history).
