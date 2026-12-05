# Prompt 15 — v0.2: Large-file performance & search index bounds

**Goal:** cut single-file parse/highlight overhead on multi-megabyte Markdown documents and add deterministic, optional size bounds for Pygments highlighting and `assets/search-index.js`.
**Depends on:** 12 (`v0.1.0`). **Can run in parallel with:** 13, 14. **Read first:** `AGENTS.md`, `docs/PRD.md` §4, §6.6, §6.7, §8, `src/md2site/markdown.py`, `src/md2site/search.py`, `src/md2site/config.py`, `tests/test_perf.py`.
**Time box:** ~1.5 h.

## Modules you own
`src/md2site/config.py`, `src/md2site/markdown.py`, `src/md2site/search.py`, `docs/configuration.md`, `docs/search-and-mermaid.md`, `tests/test_perf.py`, `tests/test_search_mermaid_assets.py`.

## Context
The v0.1.0 audit (`docs/AUDIT.md`) measured:
- 100-page cold build: `495 ms` (well under the 1.5 s budget).
- 1,000 tiny pages: `11.73 s` (`~39 MB` peak RSS).
- Single 5 MB Markdown file: `13.12 s` (`12,634 ms`).

In addition, `assets/search-index.js` currently scales linearly with `len(pages) * search.body_chars` with no upper bound on total index size, and an individual huge fenced code block (e.g., a pasted 1 MB JSON dump) runs full Pygments lexing at build time.

## Design (follow it)
1. **Profile first (before editing):**
   Run `cProfile` against a synthetic 5 MB Markdown file (both prose-heavy and code-heavy) and a 100-page corpus to identify the real hotspots in `markdown.py`, `links.py`, and `render.py`. Optimize only measured bottlenecks; keep code readable and deterministic.
2. **Code-block highlight bound (`markdown.py` + `config.py`):**
   - Add optional config key `max_highlight_bytes: int = 262144` (256 KiB; `0` disables the limit and highlights every fence) at top level of `Config` (or document its exact placement in `config.py` and `docs/configuration.md`).
   - In `_make_fence_renderer`, when `max_highlight_bytes > 0` and `len(token.content.encode("utf-8")) > max_highlight_bytes`: skip Pygments and emit the standard escaped `<div class="code-block" data-lang="..."><pre><code>...</code></pre></div>\n` block so Copy button, layout, and determinism still work cleanly.
   - Avoid unnecessary work inside `_alerts_core_rule`, `_headings_core_rule`, and plain-text extraction (`extract_text`) on huge token lists (e.g., linear single-pass scans without O(n²) slice deletions or repeated string concatenations).
3. **Optional search index bounding (`search.py` + `config.py`):**
   - Extend `SearchConfig` with `max_index_bytes: int = 0` (`0` = unlimited, preserving 100% backwards compatibility for existing sites).
   - When `max_index_bytes > 0` and the serialized `assets/search-index.js` exceeds `max_index_bytes`:
     - Deterministically shrink per-page body snippets (`"b"`) proportionally (while keeping titles `"t"`, URLs `"u"`, and headings `"h"` intact first) so every searchable page remains discoverable by title and heading; if metadata alone still exceeds the budget, truncate entries deterministically in sorted URL order and record a clear diagnostic or notice only if appropriate (keep zero surprise and 100% deterministic output).
     - Never break valid JS syntax (`window.__MD2SITE_INDEX__=[...];`) or escape rules (`</`, `\u2028`, `\u2029`).
4. **Zero new runtime dependencies** (PRD §4.3).

## Tasks
1. Profile 5 MB Markdown build (prose-heavy and code-heavy) and record before/after timings in your report.
2. Optimize measured hotspots in `src/md2site/markdown.py` (and plain-text extraction / alert scanning if quadratic or slow).
3. Add `max_highlight_bytes` to `Config` / `default_config_dict()` (validate `>= 0`) and enforce it in `_make_fence_renderer`.
4. Add `search.max_index_bytes` to `SearchConfig` / `default_config_dict()` (validate `>= 0`) and implement deterministic size budgeting in `src/md2site/search.py`.
5. Update `docs/configuration.md` and `docs/search-and-mermaid.md` with the new optional keys.
6. Add unit tests and performance regression tests.

## Tests
- `tests/test_config.py`: defaults (`max_highlight_bytes == 262144`, `search.max_index_bytes == 0`), valid overrides, negative/non-int → `ConfigError`.
- `tests/test_markdown.py`:
  - Fence under `max_highlight_bytes` gets Pygments highlighting; fence over `max_highlight_bytes` falls back to escaped `<pre><code>` with `data-lang` preserved; `max_highlight_bytes=0` highlights regardless of size.
  - Deeply nested or many blockquotes in `_alerts_core_rule` remain linear and produce identical HTML.
- `tests/test_search_mermaid_assets.py`:
  - `max_index_bytes=0` produces identical output to v0.1.0.
  - `max_index_bytes` cap produces valid `window.__MD2SITE_INDEX__=[...];` JS whose UTF-8 byte length is `<= max_index_bytes` (for realistic budgets), preserves all titles/URLs before dropping entries, and is byte-identical across repeated runs.
- `tests/test_perf.py`:
  - Keep the 100-page cold build test (`< 1.5 s`).
  - Add a large-file test (e.g., 2 MB prose + 512 KB code fence) verifying it completes quickly without timeout or quadratic blowup.

## Acceptance criteria
- [ ] Measured speedup documented for large single-file builds (especially large fenced code blocks and prose-heavy pages).
- [ ] 100-page cold build remains `< 1.5 s`.
- [ ] `max_highlight_bytes` and `search.max_index_bytes` are deterministic, validated, and backwards-compatible by default.
- [ ] `ruff check .`, `ruff format --check .`, and `pytest -q` pass.

## Out of scope
Multiprocessing / worker pools, persistent on-disk parse caches across CLI runs, replacing `markdown-it-py`, server-side search.

## Commit / handoff
`perf: optimize large-file rendering and add highlight/search bounds` → push → report (include before/after benchmark numbers).
