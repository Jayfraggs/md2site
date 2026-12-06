# Prompt 26 — Page metadata, favicon, social tags, `404.html`, `sitemap.xml`, `robots.txt`

**Goal:** published md2site docs should look finished in search results, link previews and browser tabs, and deploy cleanly to GitHub Pages and other static hosts.
**Depends on:** 22 (nav/synthetic index flags). Independent of 23–25. **Read first:** `AGENTS.md`, `00_V03_CONTEXT.md`, `PRD_v0.3_delta.md` §3 (`site_url`, `lang`, `favicon`, `description`, `social_image`, `nojekyll`), §6.
**Modules you own:** `render.py` (head), `templates/base.html`, new `templates/404.html`, new `site_files.py`, `assets.py`, `config.py`, `build.py` (emit), `links.py` (image attrs only).
**Time box:** ~2.5 h.

## Manifest features to turn green
`metadata`, `sitemap`, `llms` (file existence only — Prompt 27 implements it; leave that case skipped until then), `notfound` — group `site-meta` in `tests/fixtures/mkdocs_syntax/expected.json`.

## Tasks
1. **Config + validation:** `site_url` (must be `http(s)://…`; normalize to a trailing `/`; invalid → exit 2 with a clear message), `lang` (BCP-47-ish check), `favicon`, `description`, `social_image`, `nojekyll`. Front matter: `description`, `lang`, `image`, `noindex`, `canonical` (optional override).
2. **`<head>` output** (deterministic, escaped):
   - `<meta name="description">`: front matter → first non-empty top-level paragraph after the H1 (plain text: strip Markdown/HTML, collapse whitespace, ≤ 160 chars cut at a word boundary with `…`) → site `description` → omitted. Skip paragraphs that are only images/callouts/`[TOC]`.
   - `<html lang>`: page `lang` → config `lang` (default `en`); RTL languages (`ar`, `he`, `fa`, `ur`, `ps`, `sd`, `yi`) add `dir="rtl"` (full RTL layout polish is a COULD — at minimum, text direction is correct and nothing breaks).
   - Favicon: an emoji → inline SVG `data:` URI (`<link rel="icon" href="data:image/svg+xml,…">`, percent-encoded); a path → copied into `assets/` and linked relatively with the right `type`; none → omit (no 404 on `/favicon.ico`).
   - `<meta name="theme-color">` for light and dark (`media="(prefers-color-scheme: …)"`) from the theme tokens.
   - Open Graph: `og:title`, `og:description`, `og:type` (`article`; `website` for the index), `og:site_name`; `og:url` and `og:image` **only as absolute URLs when `site_url` is set** (relative image path resolved against it); Twitter `twitter:card` = `summary_large_image` when an image exists else `summary`.
   - `<link rel="canonical">` only when `site_url` is set (front-matter `canonical` overrides). `<meta name="robots" content="noindex">` for `noindex: true`. `<meta name="generator" content="md2site X.Y.Z">`.
3. **Site files:**
   - `404.html`: with `site_url` → full page chrome using **absolute** asset URLs derived from `site_url` (a 404 is served from arbitrary depths, so relative URLs would break; record this single, deliberate exception to Principle 1 in `docs/decisions.md`). Without `site_url` → a minimal **self-contained** page (inline CSS, no nav, no external requests). Contains a link home and, when enabled, a search hint.
   - `sitemap.xml` (only with `site_url`): all non-draft, non-`noindex`, non-synthetic pages with absolute `<loc>`; `<lastmod>` only from front-matter `date`/`updated` (Prompt 28 adds git dates); stable sorted order; valid XML (escape `&`). `404.html` excluded.
   - `robots.txt` (only with `site_url`): `User-agent: *`, `Allow: /`, `Sitemap: <site_url>sitemap.xml` — **unless** the docs dir already contains a `robots.txt`.
   - `.nojekyll` when `nojekyll: true` (needed for hosts that would otherwise ignore `_external/`).
   - **Passthrough files:** `CNAME`, `robots.txt`, `favicon.ico`, `_headers`, `_redirects`, `.well-known/**`, `humans.txt`, `ads.txt` found at the docs root are copied verbatim into the output (and registered in the stale-file manifest). Everything is deterministic; no timestamps.
4. **Images (SHOULD):** every `<img>` emitted from Markdown gets `loading="lazy"` and `decoding="async"` (skip the first image on a page so LCP isn't penalized, and skip images with an explicit `data-eager`). **COULD:** `width`/`height` from file headers for local PNG/GIF/JPEG/WebP/SVG using tiny pure-Python readers (no Pillow); ignore failures silently.
5. **Search/crawler interplay:** synthetic directory indexes (Prompt 22) are excluded from sitemap; hidden pages are *included* in the sitemap unless `noindex`.
6. **Docs:** new `docs/publishing.md` (GitHub Pages walkthrough with `site_url`, the `404.html` rule, `.nojekyll`, `CNAME`, a ready-to-copy Actions workflow snippet building with `--mode remote` or `auto`), update `docs/configuration.md`, README feature list, `CHANGELOG.md`. Optionally enable the repo's own Pages deploy (`pages.yml`) if not yet done — your call; note it in the report.

## Tests
- Manifest `metadata`, `sitemap`, `notfound` cases pass (`llms` stays skipped).
- Unit tests: description extraction (bold/links/images/code/HTML, callout-first pages, empty pages, > 160 chars, Unicode, RTL languages), favicon forms (emoji incl. ZWJ sequences and variation selectors, `.ico`, `.png`, `.svg`, URL), `site_url` validation, canonical/OG absolute-URL logic with and without a path prefix (`https://x.dev/proj/`), sitemap XML validity (parse with `ElementTree`) and escaping, passthrough copying and stale-manifest handling, `robots.txt` not overwritten when user-provided.
- Principle scan (Prompt 09 crawler): relative URLs everywhere **except** the documented `404.html` + canonical/OG/sitemap absolute URLs; no external requests in `<head>` other than `<link rel="canonical">`/OG metadata (which are not fetched).
- **Escaping property (Hypothesis):** descriptions/titles/images containing quotes, `<`, `&`, newlines never break out of attributes.
- **Stress:** add front-matter variants (huge description, 1M-char title, invalid `lang`) to `mixed_site()`.

## Acceptance criteria
- [ ] All applicable manifest cases pass; features `metadata`, `sitemap`, `notfound` registered.
- [ ] Building without `site_url` produces **no absolute URLs anywhere in the output** (verify via the crawler) and a minimal self-contained `404.html`.
- [ ] Building the repo's own `docs/` with a `site_url` yields a valid sitemap and complete OG tags (paste a head excerpt in the report).
- [ ] Small-site HTML changes are limited to the new head tags (goldens updated, listed in the report).
- [ ] `ruff` + tests + stress quick green; `md2site build docs --strict` clean.

## Out of scope
`llms.txt` (27), git-derived dates (28), RSS/Atom feeds, analytics snippets, cookie banners, i18n routing.

## Commit / handoff
`feat(meta): description, lang, favicon, social tags, canonical`, `feat(site): 404, sitemap, robots, passthrough files` → push → report (head excerpt, decisions).
