---
title: Search & Mermaid
order: 6
---

# Search & Mermaid

## Offline Full-Text Search

Standard `fetch()` calls against local JSON fail under `file://` due to browser origin restrictions. Instead, [`search.py`](../src/md2site/search.py) writes `assets/search-index.js`, assigning `window.__MD2SITE_INDEX__=[...]`.

- Clicking **Search** or pressing `Ctrl+K` / `Cmd+K` lazily injects `<script src="{root}assets/search-index.js">` the first time the modal opens.
- [`search.js`](../src/md2site/static/js/search.js) performs Unicode-aware prefix matching weighted `title > heading > body`, links heading hits directly to `page.html#id`, and renders `<mark>` highlights via DOM nodes (never raw `innerHTML`).
- Pages can opt out with `search: false` in front matter; drafts are always excluded from the search index.
- Set `search.max_index_bytes` in [Configuration](./configuration.md) to deterministically bound `assets/search-index.js` size on massive doc trees while keeping page titles, URLs, and headings searchable.

## Vendored Mermaid Diagrams

[`mermaid.min.js`](../src/md2site/static/vendor/mermaid.min.js) (`mermaid@12.3.0`, UMD/IIFE browser bundle) is vendored inside the package and emitted into `_site/assets/vendor/` **only** when at least one page contains a ` ```mermaid ` fence and `config.mermaid` is `true`.

- Only pages with Mermaid diagrams include the vendor script and [`mermaid-init.js`](../src/md2site/static/js/mermaid-init.js).
- Diagrams initialize with `securityLevel: "strict"` and automatically re-render when `app.js` dispatches `md2site:themechange`.
- If a diagram fails to parse, the source stays visible with a `"Diagram failed to render"` note.
