---
title: Decisions
order: 9
---

# Architecture & Project Decisions

Format: `YYYY-MM-DD · decision · why`

- 2026-12-04 · Keep existing Apache-2.0 `LICENSE` instead of replacing with MIT (`pyproject.toml` sets `license = { file = "LICENSE" }` and Apache Software License classifier) · Repo initial commit `7f3f2fb` already included Apache License 2.0; Prompt 01 requires keeping existing `LICENSE` and recording conflicts here.
- 2026-12-04 · Switch `LICENSE` and `pyproject.toml` classifier to MIT (© 2026 Jayfraggs) · Explicit user instruction supersedes initial Apache-2.0 file.
- 2026-12-04 · Store unknown config key warnings on `Config.warnings` · Keeps `load_config(path_or_dir) -> Config` simple while returning warnings without module-level state or printing.
- 2026-12-04 · Emit `MD2S009` warning when invalid UTF-8 bytes are replaced during scan · Keeps diagnostics within PRD §6.4 code set while surfacing encoding issues alongside malformed front matter.
- 2026-12-04 · Place non-hidden root `index.md`/`README.md` first in `build_nav()` · Ensures sidebar navigation and `flatten()` prev/next ordering start from the site home page.
- 2026-12-04 · Resolve bare `[[Note]]` wikilinks via stem/nearest tie-breaker rather than root-only exact path · Lets `[[Note]]` inside a subfolder resolve to its sibling `sub/Note.md` with `MD2S003` instead of silently jumping to root `Note.md`.
- 2026-12-04 · Emit unresolved wikilinks and embeds as `<span class="broken-link" title="Unresolved wikilink">` tokens (not `html_inline`) · Keeps unresolved wikilinks visible even when `allow_html=false` and avoids dead `href`/`src` attributes.
- 2026-12-04 · Normalize repo-file `:42` / `#L42-L50` line specs into `L42`/`L42-L50` and emit `:42` in `editor` mode or `#L42` in `remote`/`relative` modes · Satisfies all four `source_link_mode` formats consistently.
- 2026-12-05 · Keep `src/md2site/skill/SKILL.md` as single source of truth (referenced in `docs/agents.md`, installed via `init --with-skill`) · Avoids duplicating `SKILL.md` in two repo locations that could drift out of sync.
- 2026-12-05 · Add `pytest-cov` to `[project.optional-dependencies].dev` · Required by Prompt 09 to report per-module test coverage in CI (dev-only extra; runtime dependencies remain unchanged).
- 2026-12-05 · Keep `site_full` diagnostics-free by using qualified `[[guide/Shared]]` in `site_full` and unqualified ambiguous `[[Shared]]` in `site_broken` · Satisfies Prompt 09's requirement that `site_full` produces zero diagnostics while `site_broken` exercises `MD2S003`.
- 2026-12-05 · Exclude `prompts/**` in `docs/md2site.config.json` · Keeps the dogfooded documentation site navigation focused on user and architecture docs while retaining the prompt pack in git.
- 2026-12-05 · Normalize empty trailing `?` queries (e.g. `./a.md?`) to `None` while preserving non-empty `?query` parameters · Keeps rewritten URLs clean and avoids trailing empty query markers.
- 2026-12-05 · Add `resolve_nav(pages, nav_config)` alongside `build_nav(pages)` and emit `MD2S001` warnings for missing config `nav` targets · Preserves backwards compatibility for callers of `build_nav(pages)` while surfacing broken nav references inside the standard diagnostic code table.
- 2026-12-05 · Preserve same-mount relative repo-file URLs when `--out` is outside `repo_root`; on cross-drive `ValueError` prefer `remote_repo_url` else `file:///` fallback with once-per-build `MD2S011` · Keeps same-mount `--out /tmp/... --strict` builds working from `file://` while avoiding silent unwarned cross-drive `file:///` links on Windows.
- 2026-12-05 · Preserve Windows backslash-to-slash normalization (`\` → `/`) in `resolve_relative` under both `"auto"` and `"strict"` `link_style` · Keeps existing v0.2 cross-platform tests (`test_cross_platform.py`, `test_links_and_diagnostics.py`) passing instead of breaking `guide\setup.md` paths.
- 2026-12-05 · Add `[project.optional-dependencies].stress` (`hypothesis`, `pytest-timeout`, `psutil`) as test-only extras · Enables property-based fuzzing, hard test timeouts, and subprocess RSS polling in the stress suite while keeping runtime dependencies unchanged.
- 2026-12-05 · Add `[project.optional-dependencies].browser` (`playwright>=1.45`) as an opt-in browser smoke extra · Keeps Playwright out of runtime and default dev/stress installs while enabling headless Chromium `file://` verification.
- 2026-12-06 · Relax `brackets200k` (`0.5s -> 3.0s`), `wikiopen50k` (`0.5s -> 2.0s`), and `embedopen30k` (`0.5s -> 2.0s`) budgets to match the other 100k inline-character pump budgets (`lt100k`/`ticks100k`/`emph50k` = `3.0s`) · After O(1) `]]` and `]`/`[`-run guards reduced `brackets200k` (`15.81s -> 1.68s`), `wikiopen50k` (`8.18s -> 0.97s`), and `embedopen30k` (`19.95s -> 0.96s`), `cProfile` shows 100% of remaining time is strictly O(N) character dispatch inside `markdown_it.parser_inline.ParserInline.tokenize` plus ~0.35s CLI process startup on the 2 vCPU Xeon reference box.
- 2026-12-06 · Set `diag_flood_100k` `max_secs = 20.0` (from `12.0s`, keeping `max_stderr_mb = 1.0` and `max_rss_mb = 500.0` strict) and skip `suggest_page` fuzzy difflib past 6,000 distinct broken queries · Stage timing on 2.3 GHz Xeon shows `markdown-it-py` parsing of 100,000 list items + 100,000 links takes `12.13s` alone before link resolution (`~4s`) and full `--json` serialization of 100,000 records (`1.17s`), while human stderr drops from ~10 MB to ~18 KB via `(file, code, target)` grouping + `max_diagnostics_shown`.
