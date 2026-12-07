# Prompt 42 — Single-file bundle, dated collections, Atom feed

**Goal:** three publishing features that fit the offline-first identity: `md2site bundle` (the whole docs set as **one self-contained HTML file** you can email or put on a USB stick), dated collections (blogs/changelogs: `mkdocs-material` ships a `blog/posts` tree), and an Atom feed.
**Depends on:** 37 (pagination component), 26 (`site_url`), 36, 38. **Read first:** `AGENTS.md`, `00_V04_CONTEXT.md`, `PRD_v0.4_delta.md` §3 (`collections`, `bundle`), §6; `site_files.py`, `render.py`, `assets.py`.
**Modules you own:** new `bundle.py`, new `collections.py`, new `feed.py`, `cli.py`, `templates/` (collection/index), `site_files.py`.
**Time box:** ~4 h.

## Part A — `md2site bundle [PATH] [--out docs.html] [--max-asset-kb 512] [--no-search]`
1. **Output:** one `.html` file, deterministic bytes, opens from `file://`, works offline, **zero** external requests. Structure: shell (header, theme toggle, sidebar tree, search) + every page as `<section id="p-<slug>" hidden>`; the active section is chosen by `location.hash` (`#p-guide-setup`; plain `#name` only), default = first page; browser back/forward work (`hashchange`); each section keeps its own heading ids as `p-<slug>--<id>` and in-page TOC.
2. **Rewriting:** links between pages become in-bundle hash links (including fragments → `p-<page>--<id>`); external links unchanged; source-file links follow `source_link_mode` (`relative` is meaningless for a loose file → default to `remote`, else render as `<code>` with a note and `info`); images become **data URIs** up to `--max-asset-kb` (SVG sanitized/minified, raster as-is), larger assets are dropped with a visible placeholder and an `info`. Mermaid/KaTeX inlined **only if used** (warn if the file would exceed 25 MB).
3. **Search** index inlined (`--no-search` removes it); the sharded layout is flattened (single payload); same JS as the site with the base-URL logic switched to hash navigation.
4. **Print:** `@media print` shows **all sections in nav order** with page breaks and a generated table of contents — "print to PDF" produces the whole manual.
5. **Safety/limits:** the bundle reuses the build pipeline (same diagnostics; `--strict` honoured); caps: ≤ 5,000 pages (error beyond with a hint to use the site), ≤ 200 MB output; progressive rendering for big bundles (sections are plain HTML so first paint is immediate; do not `innerHTML` megabytes at once).

## Part B — collections and feed
6. **Config:** `collections: [{ "path": "blog/posts", "title": "Blog", "index": "blog/index.md", "feed": true, "per_page": 10 }]`. Pages in `path` with a front-matter `date` form a **dated collection**; undated pages in the path produce `info`; drafts and future-dated posts are excluded unless `--drafts` (future dates are compared against a fixed `build_date` option or `SOURCE_DATE_EPOCH` for determinism — never wall-clock in output).
7. **Generated pages:** a paginated collection index (newest first; title, date, description/excerpt (first paragraph, ≤ 240 chars, or an explicit `<!-- more -->` marker), tags as chips) using the Prompt-37 pagination component; per-tag views reuse the tag pages filtered by collection; `prev/next` links between posts follow date order. If `index` points at an authored page, the listing is appended; otherwise a synthetic index is created (flagged synthetic, in sitemap, **included** in search because it's a landing page).
8. **Feed:** with `site_url` set and `feed.enabled: true`, write `feed.xml` (Atom 1.0) per collection (`<collection-path>/feed.xml`): ≤ `feed.limit` (20) entries, `<id>` = canonical URL, `<updated>` from front-matter `updated`/`date`, `<summary>` from the description (escaped; no full content), author from front matter or config, `rel="self"` and `rel="alternate"` links; valid XML; deterministic. Pages get `<link rel="alternate" type="application/atom+xml">` in `<head>`. Without `site_url`: no feed, one `info` explaining why.
9. **Sitemap/llms integration:** posts appear in `sitemap.xml` with `lastmod` from `updated`/`date`; `llms.txt` lists them under the collection's title.
10. **Real-world:** the `mkdocs-material` corpus has `blog/posts` with front-matter `date` blocks (valid after Prompt 32); add a `collections` entry to its corpus config and record page counts and the feed size.
11. **Docs:** `docs/bundle.md`, `docs/collections.md`, `docs/publishing.md` (feeds + `site_url`), `docs/configuration.md`, `docs/cli.md`, `CHANGELOG.md`.

## Tests
- Bundle: structure assertions (sections, hidden/active logic via the browser suite), link-rewrite correctness (every internal link resolves to an existing section/id — crawler analogue), data-URI limits and placeholders, no external requests (browser request log), print emulation shows all sections in order, deterministic bytes, `--strict`, huge-bundle caps, search works in the bundle (queries return results; open a result → correct section), theme toggle persists, back/forward navigation, deep-link `file:///…/docs.html#p-guide-setup--install` scrolls to the heading.
- Collections: ordering with equal dates (stable tie-break by path), time zones in `date` (normalise to UTC), `<!-- more -->` excerpts, future-dated exclusion with `SOURCE_DATE_EPOCH`, pagination boundaries, tag filtering, undated posts info.
- Feed: XML validity (`ElementTree`), required Atom elements, escaping (titles with `&`, `<`, emoji), IDs stable across builds, limit, absent without `site_url`, `rel` links in page heads.
- **Stress/Hypothesis:** 5,000-page bundle within budget/memory (`bundle_5000`), 2,000-post collection, post titles/descriptions fuzzed for XML/HTML escaping (property: feed always parses and contains no raw `<` from content).

## Acceptance criteria
- [ ] `md2site bundle` on repo `docs/` produces one file that passes the browser checks (navigation, search, theme, print, zero external requests) in Chromium + Firefox.
- [ ] Collections + feed pass for the fixture and the `mkdocs-material` blog (numbers in report).
- [ ] Output deterministic (two runs identical); no wall-clock leakage.
- [ ] `ruff` + tests + stress quick + browser green; `md2site build docs --strict` clean.

## Out of scope
PDF/EPUB generation, comments/subscriptions, per-author pages, JSON Feed, podcasts.

## Commit / handoff
`feat(bundle): single-file export`, `feat(collections): dated collections and pagination`, `feat(feed): atom feeds` → push → report (bundle size for repo docs, screenshots described, feed validation).
