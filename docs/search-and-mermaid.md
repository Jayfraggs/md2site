---
title: Search & Mermaid
order: 6
---

# Search & Mermaid

## Offline Full-Text Search

Standard `fetch()` calls against local JSON fail under `file://` due to browser origin restrictions. Instead, [`search.py`](../src/md2site/search.py) writes `assets/search-index.js`, assigning `window.__MD2SITE_INDEX__=[...]`.

- Clicking **Search** or pressing `Ctrl+K` / `Cmd+K` lazily injects `<script src="{root}assets/search-index.js">` the first time the modal opens.
- [`search.js`](../src/md2site/static/js/search.js) and [`search-core.js`](../src/md2site/static/js/search-core.js) perform Unicode-aware prefix matching weighted `title > heading > body`, links heading hits directly to `page.html#id`, and renders `<mark>` highlights via DOM nodes (never raw `innerHTML`).
- Pages can opt out with `search: false` in front matter; drafts are always excluded from the search index.
- Set `search.max_index_bytes` in [Configuration](./configuration.md) to deterministically bound `assets/search-index.js` size on massive doc trees while keeping page titles, URLs, and headings searchable.

### Query Language

| Syntax | Meaning |
| --- | --- |
| `word word` | All words must match (prefix matching) |
| `"exact phrase"` | Consecutive words in a title, heading, alias or body |
| `-word`, `-"phrase"` | Exclude pages that match |
| `tag:name` | Page must carry a matching tag/keyword |
| `title:word` | Word must appear in the page title |
| `in:path` | Restrict to a directory or page path (`in:guide`) |

Unknown `field:` prefixes stay plain words; an unbalanced `"` degrades to plain words. Queries are capped at 200 characters and 8 terms (a hint is shown when truncated). Press `/` (outside inputs) as well as `Ctrl+K` / `Cmd+K` to open search.

### Ranking and Matching

- Title, heading, tag, alias (`aliases:`) and `keywords:` front-matter fields are indexed; section hits show the heading path `Page › Section › Sub` and up to three sections per page.
- Pages with more inbound links get a small boost (at most about 3.5%), so ties break toward well-linked pages.
- **Stemming** (`search.stemming`, default `true`): conservative English plural/`-ing`/`-ed`/`-er` folding (`caches` finds `cache`). Never applied to CJK or tokens containing digits.
- **Fuzzy matching** (`search.fuzzy`, default `true`): Damerau–Levenshtein distance 1 (words of 4+ letters) or 2 (8+ letters) against title/heading/tag/alias vocabulary, only when a word otherwise matches nothing. Fuzzy hits rank below exact, prefix and stem hits. When nothing matches, a *Did you mean …?* suggestion is offered.
- **CJK**: Han, Kana and Hangul runs are indexed as overlapping character bigrams (a lone character stays a unigram), so `数据库` finds `数据库连接`.
- Text is normalised with Unicode NFKC plus accent folding (`Café` = `cafe`), without breaking Kana or Hangul.
- **Privacy:** queries stay strictly in memory for the current modal session; recent queries are never written to `localStorage`, `sessionStorage`, cookies, or sent over the network.

Both scorers (`static/js/search-core.js` and the reference `tests/search_ref.py`) are kept in lockstep and compared on every curated query. The relevance suite (`tests/search_relevance/queries.json`, 101 hand-curated queries over `docs/`, the `mkdocs_syntax` fixture and the `cjk` fixture) enforces top-3 ≥ 95%, top-1 ≥ 85% and MRR ≥ 0.9 as a ratchet.

## Vendored Mermaid Diagrams

[`mermaid.min.js`](../src/md2site/static/vendor/mermaid.min.js) (`mermaid@12.3.0`, UMD/IIFE browser bundle) is vendored inside the package and emitted into `_site/assets/vendor/` **only** when at least one page contains a ` ```mermaid ` fence and `config.mermaid` is `true`.

- Only pages with Mermaid diagrams include the vendor script and [`mermaid-init.js`](../src/md2site/static/js/mermaid-init.js).
- Diagrams initialize with `securityLevel: "strict"` and automatically re-render when `app.js` dispatches `md2site:themechange`.
- If a diagram fails to parse, the source stays visible with a `"Diagram failed to render"` note.

## Interactive Diagrams (`click` & `notes`) {#mermaid-interactive}

With `"mermaid_interactive": true` (default), `md2site` parses `click` directives at build time, removes them before Mermaid sees them (keeping `securityLevel: "strict"`), validates targets through the normal link resolver (`MD2S001`/`MD2S002`/`MD2S005`), and emits `data-links` JSON on `<pre class="mermaid">`.

- Supported: `click ID "target.md#heading" ["Tooltip"] [_self|_blank|_parent|_top]` and `click ID href "target" …`.
- Rejected (`MD2S025`): `click ID call fn(...)`, bare callback identifiers, and `javascript:`/`data:`/`vbscript:` schemes.
- **Diagram notes:** Add `notes` to the fence info string (` ```mermaid notes `) and immediately follow it with a definition list (`<dt>` = node id or exact label, `<dd>` = Markdown explanation). Unmatched terms emit `MD2S025` when the conservative `flowchart`/`graph` extractor is confident.

Live example:

```mermaid notes
flowchart LR
  Scan[Scan Markdown] --> Build[Build Site]
  Build --> Check[Check Links]
  click Scan "./architecture.md" "Architecture overview"
  click Check "./checking-links.md" "Link checking"
```

Build
:   Two-pass deterministic compiler emitting offline-ready HTML.
