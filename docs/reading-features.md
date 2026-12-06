---
title: Reading Features & Link Graph
order: 8
---

# Reading Features & Link Graph

`md2site` pairs offline reader navigation aids with a deterministic internal link graph ([`graph.py`](../src/md2site/graph.py), [`tags.py`](../src/md2site/tags.py), [`gitdates.py`](../src/md2site/gitdates.py)).

## Backlinks Panel

When `"backlinks": true` (default), every page linked to by at least one other page displays a **Backlinks** section at the bottom of the article linking to all inbound pages using `file://`-safe relative URLs.

- Up to **20** inbound links render inline, with up to **100** additional links collapsed inside `<details class="backlinks-more">` (large hub pages stay bounded under O(1) HTML size).
- Pages with zero inbound links omit the panel.

## Edit Link & Last Updated Dates

- **Edit this page**: Set `"edit_url": "https://github.com/org/repo/edit/main/{path}"` (or omit `edit_url` when `"remote_repo_url"` is configured) to render an external edit link in the article footer with `target="_blank" rel="noopener"`. `{path}` expands to the POSIX path relative to `repo_root`. Opt out per page with front matter `edit: false`.
- **Last updated `<time>`**: Explicit front-matter `updated` or `date` renders in the article footer and feeds `sitemap.xml` `<lastmod>`.
- **Git commit dates (`"git_dates": true`)**: When enabled (default `false`), `md2site` performs a single streaming `git log` pass over `docs_dir` (terminating early once every page is matched) to populate `<time datetime="...">` and `sitemap.xml` `<lastmod>` without touching `check` speed. Falls back silently outside Git repositories.

## Tags Index & Tag Chips

When `"tags": true` (default) and at least one non-draft page defines front-matter `tags`:

- Each page renders clickable `.tag-chip` links in its footer.
- Builds emit static `tags/index.html` and `tags/<slug>.html` pages plus search index entries, working cleanly over `file://` with zero JavaScript required.
- Tag slug collisions resolve deterministically (`-2`, `-3`, …) with an `MD2S008` warning. Synthetic tag pages are excluded from `sitemap.xml` and `llms.txt`.
- If no pages in the site declare tags, no `tags/` directory is created.

## Reader Interactions (`app.js` & `search.js`)

- **Image lightbox**: Enabled by default (`"lightbox": true`). Clicking (or pressing `Enter`/`Space` on) an article image opens a native `<dialog>` overlay closing on `Escape`, Close button, or backdrop click with focus restoration. Linked images (`<a href=...><img></a>`) and images inside `.no-lightbox` are skipped.
- **Heading anchor copy**: Clicking any heading `#` link copies the full section URL to the clipboard (with `execCommand` fallback) and announces `"Link copied"` to `#a11y-announcer`.
- **Search modal polish**: Press `/` outside form inputs (in addition to `Ctrl/Cmd+K`) to open search; results display hit counts, `path › Section` context, and matching tag pills.

## Link Graph CLI (`md2site graph`)

Run `md2site graph [PATH]` to inspect internal Markdown/wikilink/clean-link connectivity:

- Summary counts: pages (`nodes`), resolved internal links (`edges`), `orphans` (non-home pages with 0 inbound links), and `dead_ends` (0 outbound links).
- Flags: `--orphans`, `--dead-ends`, `--top N`, `--json` (full adjacency/stats payload), and `--dot` (Graphviz DOT digraph).
