---
title: Navigation & Importing
order: 4.5
---

# Navigation & Importing

By default `md2site` builds the sidebar hierarchically from directory names, page `order:` front matter, and page titles. When migrating from **mdBook**, **MkDocs**, or **Docsify**, you can import your existing navigation file automatically or explicitly with zero changes to your Markdown pages.

## Precedence & Sources (`nav_from`)

When resolving navigation, `md2site` applies strict precedence:

1. **Explicit `nav` in `md2site.config.json`** — highest priority; overrides all imported files.
2. **`nav_from`** (`"auto"` default):
   - `"auto"`: searches in order:
     1. `mkdocs.yml` or `mkdocs.yaml` in `docs_dir`, then in its parent / `repo_root` when its top-level `docs_dir:` (defaulting to `docs`) resolves to your built `docs_dir` — **provided it defines a non-empty `nav:` block**.
     2. `SUMMARY.md` in `docs_dir` (mdBook format).
     3. `_sidebar.md` in `docs_dir` (Docsify format).
     4. Directory-order fallback (`"none"`).
   - `"mkdocs"` / `"summary"` / `"sidebar"`: forces a specific importer; missing files emit `MD2S020` and fall back safely to directory navigation.
   - `"none"`: disables auto-discovery and always uses directory order (treating `SUMMARY.md` / `_sidebar.md` as ordinary files).

Active `SUMMARY.md` / `_sidebar.md` / `mkdocs.yml` files are excluded from built HTML pages, `sitemap.xml`, `llms.txt`, and `search-index.js`. Editing any active navigation file during `md2site serve --watch` triggers a clean rebuild automatically.

## Supported Formats

### mdBook (`SUMMARY.md`) & Docsify (`_sidebar.md`)

- Prefix chapters before the first heading, nested `-` / `*` / `+` lists (with 2-space, 4-space, or tab indentation; mixed tabs+spaces warn cleanly via `MD2S020`), and suffix chapters after `---` separators.
- `# Part Title` section headers (skipping a single leading `# Summary` title).
- Angle-bracket destinations (`<my page.md>`), `%20` percent-encoded paths, `#fragment` links, balanced parentheses in filenames, empty-target draft items (`[Draft Chapter]()`, info `MD2S020`), external `http(s)://` links, and non-Markdown assets under `docs_dir`.
- Duplicate targets remain listed cleanly as non-link labels (info `MD2S020`).
- YAML front matter, fenced code blocks, and HTML comments inside `SUMMARY.md` / `_sidebar.md` are skipped while preserving original 1-based line numbers for diagnostics.

> [!NOTE]
> **`graph --orphans` semantics:** `md2site graph` tracks links inside Markdown content bodies, not navigation files. A page listed in `SUMMARY.md`, `mkdocs.yml`, or `_sidebar.md` that has no inbound Markdown links still reports under `md2site graph --orphans`.

### MkDocs (`mkdocs.yml`)

`md2site` parses **only the top-level `nav:` block** (plus the column-0 `docs_dir:` scalar hint) using a dependency-free linear YAML subset parser:

- Supports `- Label: path.md`, bare `- path.md` (derives label from page H1 / title), `- Section:` nested groups, `- Label: https://...`, bare external URLs, single/double-quoted keys & values, inline `# comments`, and flow lists (`[a.md, b.md]`).
- All keys outside `nav:` (such as Material `!!python/name:...` extensions, `&anchors`, `*aliases`, and `!ENV`) are silently ignored.
- Unsupported YAML constructs encountered **inside `nav:`** (`!!tags`, `&anchors`, `*aliases`, `!ENV`, tab indentation) emit an `MD2S009` warning with exact line numbers while continuing to resolve remaining entries.
- If `mkdocs.yml` omits `nav:` or defines an empty `nav: []`, navigation falls back cleanly to directory order.

## Unlisted Pages (`nav_unlisted`) & Synthetic Section Pages

- **`nav_unlisted: "append"` (default):** Visible pages omitted from the imported navigation file are automatically collected under a collapsed **"Other pages"** group at the bottom of the sidebar so every built page remains reachable over `file://` without JavaScript.
- **`nav_unlisted: "hide"`:** Omitted pages are still built and indexed for offline search (`search-index.js`) and `md2site check`, but omitted from the sidebar. Hidden pages (`hidden: true`) are never included in navigation.
- **Section containers without index pages:** Group containers like `- Guide:` in `mkdocs.yml` or unlinked parent items in `SUMMARY.md` receive synthetic HTML section index pages (`<dir>/index.html` when free, or `_sections/<slug>.html` when an existing page already owns `<dir>/index.html`) so both full and `nav_mode: "windowed"` builds work cleanly without JavaScript. Synthetic section pages are excluded from `sitemap.xml`, `llms.txt`, and search indexes.
- **Labels & Previous/Next:** Imported labels override sidebar display and Previous/Next footer titles without altering page `<h1>` headings or `<title>` metadata unless overridden by page front matter.

## Non-Goals

- Complex MkDocs third-party navigation plugins (`awesome-pages` `.pages`), Docusaurus `sidebars.js` JavaScript modules, Hugo `menu:` front matter, and interactive UI editors are intentionally out of scope. See [Adopting md2site](./adopting.md) for migration workflows.
