---
title: Architecture
order: 8
---

# Architecture

`md2site` uses a deterministic two-pass pipeline orchestrated by [`run_pipeline`](../src/md2site/build.py) so cross-page titles, aliases, and heading anchors are indexed before any link is rewritten.

```mermaid
flowchart LR
  Scan["1. scan (scanner.py)"] --> Parse["2. parse (markdown.py)"]
  Parse --> Index["3. index (nav.py, links.py, wikilinks.py)"]
  Index --> Resolve["4. resolve (links.py, diagnostics.py)"]
  Resolve --> Render["5. render (render.py, search.py)"]
  Render --> Emit["6. emit (assets.py)"]
```

- `md2site check` stops right after **resolve** and writes nothing to disk.
- `md2site build` runs all 6 stages, skipping byte-identical writes and removing stale outputs via `.md2site-manifest.json`.
- `md2site watch` keeps the previous `Site` in memory, taking a single-page incremental fast path when only body prose changes.

## Module Map

| Module | Responsibility |
|---|---|
| [`config.py`](../src/md2site/config.py) | Load/validate `md2site.config.json`, zero-config defaults, `repo_root: "auto"` |
| [`model.py`](../src/md2site/model.py) | Shared `Page`, `Heading`, `NavNode`, `Diagnostic`, `AssetCopy`, `Site` dataclasses |
| [`frontmatter.py`](../src/md2site/frontmatter.py) | Built-in YAML-subset front matter parser with bounded `max_front_matter_bytes` line scan |
| [`scanner.py`](../src/md2site/scanner.py) | Sorted recursive walk, excludes, draft/hidden handling, body reuse, `MD2S008`/`MD2S009` |
| [`nav.py`](../src/md2site/nav.py) | Folder hierarchy, sorting (`order` → prefix → name), O(N) breadcrumb table, `flatten()` |
| [`markdown.py`](../src/md2site/markdown.py) | `MarkdownIt` factory, O(N) tasklists/brackets, inline extensions, Pygments/Mermaid fences, plain text |
| [`ext_blocks.py`](../src/md2site/ext_blocks.py) & [`ext_math.py`](../src/md2site/ext_math.py) | Admonitions, VitePress containers, tabs, and Pandoc TeX math scanner (`MD2S014`, `MD2S015`) |
| [`links.py`](../src/md2site/links.py) & [`graph.py`](../src/md2site/graph.py) | Clean/relative/repo/external rewriting, trigram suggestions, and internal page `LinkGraph` |
| [`wikilinks.py`](../src/md2site/wikilinks.py) & [`tags.py`](../src/md2site/tags.py) | Inline `[[...]]` / `![[...]]` resolver and tag index / synthetic `tags/<slug>.html` generator |
| [`diagnostics_catalog.py`](../src/md2site/diagnostics_catalog.py) & [`diagnostics.py`](../src/md2site/diagnostics.py) | Single-source `MD2S001`–`MD2S015` catalog, `explain.py`, grouped reports, and JSON schema |
| [`patches.py`](../src/md2site/patches.py) & [`llms.py`](../src/md2site/llms.py) | Unified diff patch suggestions (`fix --write`) and `llms.txt` / `llms-full.txt` / `.md` generation |
| [`site_files.py`](../src/md2site/site_files.py) & [`gitdates.py`](../src/md2site/gitdates.py) | Head/OG/favicon metadata, `404.html`, `sitemap.xml`, `robots.txt`, image dims, and `git log` dates |
| [`render.py`](../src/md2site/render.py) | Jinja2 `PackageLoader` templates, windowed nav & synthetic dir indices, backlinks, `RenderSession` |
| [`search.py`](../src/md2site/search.py) | Offline `assets/search-index.js` or sharded `search-index-meta.js` + `search-body-N.js` generator |
| [`assets.py`](../src/md2site/assets.py) | Static/copy emission with atomic write-if-changed skipping and stale cleanup |
| [`server.py`](../src/md2site/server.py) & [`watcher.py`](../src/md2site/watcher.py) | `ThreadingHTTPServer`, `/__md2site/events` SSE live reload, 150 ms debouncer, single-page incremental fast path |
| [`hook.py`](../src/md2site/hook.py) & [`init_cmd.py`](../src/md2site/init_cmd.py) | Post-edit stdin hook and `init` project/skill scaffolding |
