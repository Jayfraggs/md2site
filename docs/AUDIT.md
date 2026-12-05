---
title: Final Audit (v0.1.0)
order: 12
---

# Final Audit — md2site v0.1.0

**Verdict:** **GO** for announcing `v0.1.0` (subject to the standard manual browser `file://` pass in Chromium/Firefox).  
**Scope evaluated:** Commit `c245666` built as a non-editable wheel in a fresh clone (`/tmp/audit_clone`) and fresh virtual environment (`/tmp/audit_venv`), plus cross-platform GitHub Actions CI ([run 47500299744](https://github.com/Jayfraggs/md2site/actions/runs/47500299744)).

---

## 1. Traceability Matrix (PRD §5–§10 & §12)

| Requirement | Status | Evidence |
|---|---|---|
| PRD §5 CLI contract (`init`, `build`, `check`, `watch`, `hook`, `--version`, zero-config, streams, exit codes `0`/`1`/`2`) | `done` | Fresh wheel `md2site --version` -> `md2site 0.1.0`; zero-config build `85 ms` (`exit 0`); `check site_broken --json` single stdout JSON (`exit 1`); `md2site --help` & `tests/test_cli_build_init_check.py` |
| PRD §6.1 `init` (`md2site.config.json`, `custom.css`, `.gitignore` at git root, `--force`, `--with-skill`) | `done` | `md2site init --help`; `src/md2site/init_cmd.py`; verified by `tests/test_cli_build_init_check.py` & `tests/test_skill_and_hook.py` |
| PRD §6.2 Scanning, front matter, titles, ordering, `<details>/<summary>` nav, TOC scrollspy, breadcrumbs, prev/next | `done` | `src/md2site/scanner.py`, `frontmatter.py`, `titles.py`, `nav.py`, `render.py`; verified by `tests/test_scanner_nav.py`, `tests/test_titles.py`, `tests/test_frontmatter.py`, `tests/test_render.py` |
| PRD §6.3 Link resolution (`.md`, dir index, wikilinks tie-break, asset copy, `repo_file` modes, `#anchor`, `/root`, `autolink_code_paths`, `MD2S006`/`007`/`008`) | `done` | `src/md2site/links.py`, `wikilinks.py`; verified by `tests/test_links_and_diagnostics.py`, `tests/test_cross_platform.py`, `tests/test_site_crawl.py` (strict crawl of `site_full`: 7 pages, 0 dead refs) |
| PRD §6.4 Structured diagnostics (`MD2S001`–`MD2S010`, `--json` schema, `difflib` suggestions) | `done` | Live run `md2site check /tmp/audit_clone/tests/fixtures/site_broken/docs --json` emitted all 10 codes (`MD2S001`–`MD2S010`) cleanly (`duration_ms: 15`, `EXIT=1`) |
| PRD §6.5 Theming & light/dark (`:root` / `[data-theme="dark"]` CSS vars, flicker-free `<head>` script, dual Pygments CSS, `custom.css` last) | `done` | `src/md2site/templates/base.html`, `src/md2site/static/js/theme-init.js`, `src/md2site/markdown.py`; verified by `tests/test_render.py` & `tests/test_readme_and_docs.py` |
| PRD §6.6 Markdown features & reader UX (GFM, alerts, Pygments, anchors, copy button, vendored Mermaid, print CSS, a11y) | `done` | `src/md2site/markdown.py`, `static/js/app.js`, `static/js/mermaid-init.js`, `static/vendor/mermaid.min.js`; verified by `tests/test_markdown.py` & `tests/test_search_mermaid_assets.py` |
| PRD §6.7 Offline search (`assets/search-index.js`, lazy script load, Ctrl/Cmd+K modal, weighted scoring, `<mark>`) | `done` | `src/md2site/search.py`, `static/js/search.js`; verified by `tests/test_search_mermaid_assets.py` (including Node scorer execution) |
| PRD §6.8 Watch (`127.0.0.1`, `watchdog` debounce, serve-time SSE reload, incremental/full rebuild, path traversal protection) | `done` | Live watch test against wheel CLI: SSE `event: reload\ndata: reload` delivered after file edit; `/../../etc/passwd` -> `403 Forbidden`; `tests/test_server_and_watcher.py` |
| PRD §7 Config schema (defaults, unknown key warnings, invalid value exit 2, `repo_root: "auto"`) | `done` | `src/md2site/config.py`; verified by `tests/test_config.py` |
| PRD §8 Non-functional (`file://`, < 1.5 s / 100 pages, determinism, Python 3.11–3.13 × Linux/macOS/Windows) | `done` | `tests/test_perf.py`: `100-page cold build: 495 ms (0.495s)`; GitHub Actions CI matrix 9/9 OS×Python jobs passed ([run 47500299744](https://github.com/Jayfraggs/md2site/actions/runs/47500299744)) |
| PRD §9 Non-goals & §4.3 small dependency tree (5 runtime deps only) | `done` | `[project].dependencies` in `pyproject.toml` lists only `markdown-it-py`, `mdit-py-plugins`, `pygments`, `jinja2`, `watchdog`; stdlib `argparse` CLI |
| PRD §10 Agent integration (`SKILL.md`, `init --with-skill`, `AGENTS.md` snippet, `md2site hook`) | `done` | `src/md2site/skill/SKILL.md`, `src/md2site/hook.py`, `docs/agents.md`; verified by `tests/test_skill_and_hook.py` |
| PRD §11 COULD `nav` override in `md2site.config.json` | `partial` (deferred) | Auto-nav + front-matter `order` / `hidden` implemented; explicit config `nav` override intentionally deferred to v0.2 in `docs/TODO.md` |
| PRD §12.1 Zero-config fresh build < 5 s (`uvx` untested pre-PyPI) | `partial` | Wheel fresh-venv zero-config build completed in `85 ms`; `uvx --from md2site-cli` requires Jay enabling PyPI Trusted Publishing (`v0.1.0` GitHub Release already live) |
| PRD §12.2 Zero dead internal references across `_site/` | `done` | Crawler passed on both `site_full` (`7 HTML files clean, 0 dead internal refs`) and dogfood `docs/` (`12 HTML files clean, 0 dead internal refs`), plus `tests/test_site_crawl.py` |
| PRD §12.3 `check --json` on `site_broken` matches seeded diagnostics | `done` | All 10 seeded diagnostics (`MD2S001`–`MD2S010`) matched exact file, line/code, and suggestions |
| PRD §12.4 `watch` edit reloads connected browser | `done` | Automated HTTP + SSE client verified `/__md2site/events` emitted `reload` and next `GET /index.html` served edited content |
| PRD §12.5 Forbidden-pattern scan (`type="module"`, `fetch(`, root-abs URLs, `<base>`, external `<head>`) | `done` | Clean across all HTML & runtime JS assets (`search-index.js` data text excluded from `fetch(` grep because `docs/PRD.md` mentions `No fetch()` in documentation prose) |
| PRD §12.6 Manual `file://` browser pass (Chrome + Firefox) | `manual` | Automated DOM/CSS/JS unit & crawler checks pass; visual FOUC, dark/light toggle, Mermaid render, copy button, and mobile drawer await owner desktop browser check |

---

## 2. Adversarial Pass Log

All adversarial checks ran against the built `0.1.0` wheel in `/tmp/audit_venv`:

| Case | Outcome | Notes |
|---|---|---|
| Empty docs dir | `pass` | `exit 0` in `30 ms`; generates landing `index.html` and static assets |
| Non-Markdown files only | `pass` | `exit 0` in `30 ms`; generates landing `index.html` without crash |
| Single 5 MB Markdown file | `pass` | `exit 0` in `13.12 s` (build `12,634 ms`); no crash (`100`-page perf benchmark remains `495 ms`) |
| 1,000 tiny Markdown files | `pass` | `exit 0` in `11.73 s` (`1,005` files written, `39,960 KB` peak child RSS) |
| Filenames: spaces, `#`, `?`, `%`, unicode, emoji, 200-char name, `.dotdir`, `Foo.md` + `foo.md` | `pass` | `exit 0`; hrefs properly percent-encoded (`a%23b.html`, `why%3F.html`, `100%25done.html`, unicode/emoji valid); `.dotdir` excluded |
| Case-insensitive FS (`setup.md` vs `./Setup.md`, Windows cross-drive `D:`/`C:`, CRLF vendor hash) | `fixed` | Caught by CI matrix on `windows-latest` & `macos-latest` in run `47500094822`; fixed in commit `b121636` (`.gitattributes`, `links.py` lookup order & `as_uri()` fallback), all 11 CI jobs green in run `47500299744` |
| Symlink loop + symlinked `docs_dir` + binary `.md` + BOM/CRLF + empty/unclosed/bad front matter | `pass` | `exit 0` in `44 ms`; symlink loop avoided, binary/unclosed/malformed FM emit `MD2S009` warnings and still build cleanly |
| Unreadable `.md` file (`chmod 000`) | `pass` | Clean `exit 2` (`Permission denied`) with zero Python traceback per PRD §5 I/O error contract |
| Links: `[x]()`, `[x](#)`, `[x](<>)`, `javascript:`, `data:`, `file:///`, `..` escaping `repo_root` | `pass` | `javascript:`, `data:`, `file:///` left inert (`markdown-it` `validateLink` + rewriter guard); empty `#` emits `MD2S005`; `..` escaping `repo_root` emits `MD2S007` |
| Link with query string `./ok.md?v=1#sub` | `P2 logged` | Treats `?v=1` as filename part and emits `MD2S002`; logged in `docs/TODO.md` for v0.2 |
| Wikilinks: `[[]]`, `[[\|label]]`, `[[outer [inner]]]`, inside tables/lists/headings | `pass` | Degenerate forms do not crash; `[[outer [inner]]]` emits `MD2S004` broken span; valid wikilinks inside tables/lists/headings resolve to `./ok.html` |
| Raw `<script>` (`allow_html` true/false) + XSS in front-matter `title`, `site_title`, and filenames | `pass` | `allow_html=false` escapes body `<script>`; front-matter `title`, `site_title`, and filenames are always Jinja2-escaped in HTML templates |
| Unsafe `output_dir` (`docs`, `repo_root`, `/`, parent dir) | `pass` | All refused with `exit 2`; pre-existing files untouched |
| Concurrent builds (two parallel CLI builds) | `pass` | Both exited `0` (`97 ms` / `98 ms`) cleanly |
| Mid-write interrupt / non-atomic write (`assets.py:write_if_changed`) | `fixed` | Fixed P1 in commit `c245666`: writes go via sibling `NamedTemporaryFile` + `os.replace` with `finally` temp cleanup; regression test `test_write_if_changed_is_atomic_on_interrupt` added |
| `watch` port already in use + path traversal (`/../../etc/passwd`, `%2e%2e`, `//etc/passwd`) | `pass` | Server retries next 20 ports cleanly; traversal probes returned `403 Forbidden` / `404 Not Found` |

---

## 3. Repository Hygiene & Decision Review

- **Tracked files check:** `git ls-files` contains zero `_site/`, `.venv/`, `dist/`, or `.coverage` artifacts.
- **License files:** `LICENSE` (MIT) and `THIRD_PARTY_LICENSES.md` present at root and packaged in both wheel `.dist-info/licenses/` and sdist.
- **No leaked personal paths:** `git grep -nE '/Users/|/home/|C:\\\\Users'` matches only documentation examples (`PRD.md`, prompt specs) and unit-test string literals (`test_cross_platform.py`, `test_links_and_diagnostics.py`, `test_site_crawl.py`).
- **Version consistency:** `__version__ == "0.1.0"`, `CHANGELOG.md` has `## [0.1.0] - 2026-12-05`, git tag `v0.1.0` published cleanly, and README CLI examples match live `--help` output.
- **Decisions review (`docs/decisions.md`):** Reviewed all 12 entries; none contradict PRD §4 Principles. (`pytest-cov` was added as a dev-only extra; runtime dependencies remain strictly the 5 approved packages.)

---

## 4. Remaining Risks

1. **Unverified PyPI & Pages host flows:** `PUBLISH_TO_PYPI` and `ENABLE_PAGES` are repo variables to be enabled by the maintainer after configuring PyPI Trusted Publishing and GitHub Pages settings; `uvx --from md2site-cli md2site build` cannot be smoke-tested until PyPI publication occurs.
2. **Untested human desktop rendering (`file://`):** Headless CI and HTML crawlers verified markup, CSS tokens, JS syntax, and Mermaid bundle integrity, but real visual rendering across Chrome, Firefox, and Safari under `file://` requires manual verification.
3. **Host-relative external `--out` links:** When `--out` sits outside `repo_root` on the same mount, `relative` repo-file links depend on that machine's directory layout (use `--mode remote` for portable multi-machine hosting).

---

## 5. v0.2.0 Addendum

All five planned v0.2 improvements and fresh-wheel packaging checks were verified cleanly:

- **Packaging & CLI:** Built `md2site_cli-0.2.0-py3-none-any.whl` (`1,672,434 bytes`) and `md2site_cli-0.2.0.tar.gz` (`2,560,721 bytes`), installed into a fresh non-editable venv (`md2site --version` -> `md2site 0.2.0`), and verified `md2site check docs --json` (`13` pages, `0` errors, `0` warnings) + strict build (`224 ms`).
- **Prompt 13 (`?query` parameters):** Verified `./guide.md?tab=1#intro` -> `./guide.html?tab=1#intro` via wheel CLI and crawler; `%3F` literal `?` filenames remain intact.
- **Prompt 14 (explicit `nav` override):** Verified custom config `nav` ordering, label overrides, `"dir/"` auto-expansion, active `<details open>`, `prev`/`next`, unlisted page availability, and `MD2S001` missing-target diagnostics.
- **Prompt 15 (performance & bounds):** 100-page cold build improved to `468 ms` (`0.468 s`); 1 MB JSON code fence dropped from `1.996 s` to `60 ms` (`max_highlight_bytes=262144`); deterministic `search.max_index_bytes` verified.
- **Prompt 16 (exact inline diagnostic lines):** Verified exact 1-based line reporting across multi-line paragraphs, lists, GFM tables, GitHub callouts, CRLF files, and YAML front-matter offsets (`line == 5` on front-matter + multi-line wheel test).
- **Prompt 17 (external `--out` handling):** Verified same-mount `--out` outside `repo_root` (`../repo/src/app.py#L1` cleanly resolved) and simulated Windows cross-drive fallback (`remote_repo_url` preference + once-per-build `MD2S011`).
