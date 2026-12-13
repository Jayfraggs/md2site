---
title: TODO
order: 11
---

# TODO

Items parked from prompts or deferred for later prompts.

- [x] Implement config loading, scanner, title derivation, and navigation builder (Prompt 02).
- [x] Implement Markdown engine, alerts, fences, headings, and text extraction (Prompt 03).
- [x] Implement link rewriter, wikilinks, source-file linking, and diagnostics (Prompt 04).
- [x] Implement Jinja2 templates, theme, CSS/JS, and reader UI (Prompt 05).
- [x] Implement offline JS search index/modal, vendored Mermaid, and asset emission (Prompt 06).
- [x] Implement build pipeline, init, check, watch, and CLI wiring (Prompt 07).
- [x] Implement agent skill, hook command, and AGENTS.md snippet (Prompt 08).
- [x] Consolidate fixtures, golden tests, site crawler, and perf tests (Prompt 09).
- [x] Write README with overview diagram and dogfooded docs (Prompt 10).
- [x] Expand CI matrix, add release/pages workflows, bump 0.1.0, and tag release (Prompt 11).
- [x] Complete Prompt 12 final audit (`docs/AUDIT.md`).

## v0.2.0

- [x] Preserve/strip `?query` parameters cleanly when resolving local `.md` document links (Prompt 13).
- [x] Add optional explicit `nav` ordering override in `md2site.config.json` (Prompt 14).
- [x] Improve performance for multi-megabyte Markdown pages and bounded indexing for very large doc trees (Prompt 15).
- [x] Improve diagnostic line precision for inline links inside multi-line Markdown paragraphs (Prompt 16).
- [x] Support relative external link mapping when `--out` is placed outside `repo_root` (Prompt 17).
- [x] Sync docs/CHANGELOG, bump `0.2.0`, verify fresh wheel + CI, and tag `v0.2.0` (Prompt 18).

## v0.3.0

- [x] Clean, extensionless, and `.html` link resolution (`link_style`: `"auto"` / `"strict"`, `MD2S012`, verbatim manifests) (Prompt 19).
- [x] Subprocess stress harness, `budgets.toml`, scaling slope checks, adversarial catalog, ReDoS AST audit, chaos/FS edge tests (Prompt 20).
- [x] Hypothesis property tests, server/watch storm stress, real-world OSS corpora ratchet, optional browser smoke, and `.github/workflows/stress.yml` (Prompt 21).
- [x] Replace `_glob_to_regex` in `src/md2site/scanner.py` with a linear-time Thompson-NFA glob matcher in [`src/md2site/globs.py`](../src/md2site/globs.py) (P22, completed in v0.4.0).
- [x] Fix v0.3 scalability & O(N^2) bottlenecks: windowed navigation, trigram typo index, wikilink resolution cache, O(N) tasklists & bracket memoization, bounded front matter scan, grouped/capped terminal diagnostics, and search index sharding (Prompt 22).
- [x] Inline Markdown extensions (`linkify`, `==mark==`, `~sub~`, `^sup^`, `:emoji:`, `<dl>`, `{#id}`, `[TOC]`, code-fence meta) (Prompt 23).
- [x] Admonitions (`!!!`/`???`), VitePress containers (`:::`), and accessible content tabs (`===`) (Prompt 24).
- [x] Pandoc TeX math scanner and conditional vendored KaTeX MathML output (`MD2S014`) (Prompt 25).
- [x] Site/page metadata, SEO tags, RTL `lang` support, `404.html`, `sitemap.xml`, `robots.txt`, `.nojekyll`, and root passthroughs (Prompt 26).
- [x] Diagnostics catalog, `explain`, `check --suggest-patch`, `fix --write`, `llms.txt`, and refreshed `SKILL.md` / `hook` (Prompt 27).
- [x] Link graph (`md2site graph`), backlinks panel, `edit_url`, `git_dates`, tags index, `<dialog>` lightbox, and WCAG AA contrast suite (Prompt 28).
- [x] Optional `--jobs N` multiprocessing worker pool for >2,000-page sites (`build.py` + `parallel.py`) when single-process linear scaling meets budgets cleanly (implemented in Prompt 38 with `jobs: 1` default after 4,000-page benchmark decision).
- [ ] Paginate/cap `render_dir_children_fallback` on giant flat directories with root `index.md` (10k flat pages produced 437 KB `index.html`, while inner pages stayed 8.9 KB; P2 from Prompt 29 adversarial pass).
- [ ] Support KaTeX `htmlAndMathml`, `// [!code]` line markers, versioned docs, and i18n/RTL layout polish (v0.4 backlog).
- [ ] Optional SARIF export (`--sarif`) for CI code-scanning integration (parked from Prompt 34 out-of-scope).
- [x] Diagnostic `info` level, `ignore` globs, inline suppression comments, line-independent baselines, and read-only `md2site doctor` (Prompt 34).
- [x] Bounded MDX-lite (`.mdx`, `<Tabs>`), build-time includes (`{{#include}}`, `{{#rustdoc_include}}`, `--8<--`, `MD2S017`), and shared foreign-syntax detectors (`MD2S016`) (Prompt 35).
- [x] Navigation import from `SUMMARY.md` (mdBook), `mkdocs.yml` (`nav:` subset), and `_sidebar.md` (Docsify), `nav_from` / `nav_unlisted` modes, synthetic section pages, and `MD2S020` diagnostics (Prompt 36).
- [x] Opt-in external link checker (`md2site check --external [--refresh] [--allow-private]`, `extcheck.py`, `MD2S018`, `external_check` config, deterministic hash-trailed cache with stale-if-error, safe 301/308 patches via `fix --external`) (Prompt 39).
- [ ] Optional search synonyms files and non-English per-language stemmers (parked from Prompt 40 out-of-scope).
- [x] `html_policy: "sanitize"` strict allowlist HTML sanitizer + XSS suite, site extension points (`head_html`, `body_end_html`, `extra_css`, `extra_js`, `templates_dir`), and opt-in `csp: true` strict SHA-256 Content-Security-Policy `<meta>` (Prompt 43).
- [ ] Single-file `md2site bundle` archive, front-matter `collections`, and Atom/RSS `feed` emission (cut from v0.4 per `PRD_v0.4_delta.md` §6; revisit in future minor release).
