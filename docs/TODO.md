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
- [ ] Harden `_glob_to_regex` in `src/md2site/scanner.py` against superlinear backtracking on patterns containing multiple `**/` segments (P22).
- [x] Fix v0.3 scalability & O(N^2) bottlenecks: windowed navigation, trigram typo index, wikilink resolution cache, O(N) tasklists & bracket memoization, bounded front matter scan, grouped/capped terminal diagnostics, and search index sharding (Prompt 22).
- [ ] Optional `--jobs N` multiprocessing worker pool for >2,000-page sites (`build.py`) when single-process linear scaling meets budgets cleanly (parked from Prompt 22 Task 10).
