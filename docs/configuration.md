---
title: Configuration
order: 3
---

# Configuration

`md2site` looks for `md2site.config.json` in the target directory (without walking upward). If none exists, it runs with built-in defaults via [`load_config`](../src/md2site/config.py). Paths in the config file are resolved relative to the config file's directory.

## Full Default Schema

```json
{
  "site_title": "Project Documentation",
  "site_url": "",
  "lang": "en",
  "favicon": "",
  "description": "",
  "social_image": "",
  "nojekyll": true,
  "docs_dir": ".",
  "output_dir": "_site",
  "repo_root": "auto",
  "exclude": [],
  "link_style": "auto",
  "url_prefix": "",
  "link_map": {},
  "link_ignore": [],
  "ignore": [],
  "baseline": "",
  "mdx": true,
  "foreign_syntax_warnings": true,
  "includes": {
    "enabled": true,
    "max_depth": 8,
    "max_bytes": 1000000,
    "roots": [
      "file",
      "docs",
      "repo"
    ]
  },
  "redirects": {
    "enabled": true,
    "formats": [
      "html"
    ]
  },
  "cache": {
    "enabled": true,
    "dir": ".md2site-cache"
  },
  "external_check": {
    "timeout": 10,
    "concurrency": 8,
    "retries": 1,
    "ttl_hours": 168,
    "ignore": [],
    "per_host": 2
  },
  "jobs": 1,
  "nav_mode": "auto",
  "nav_from": "auto",
  "nav_unlisted": "append",
  "nav_window_threshold": 150,
  "nav_sibling_limit": 50,
  "source_link_mode": "relative",
  "remote_repo_url": "",
  "remote_branch": "main",
  "editor_scheme": "vscode",
  "autolink_code_paths": false,
  "wikilinks": true,
  "obsidian": false,
  "allow_html": true,
  "html_policy": "allow",
  "mermaid": true,
  "mermaid_interactive": true,
  "linkify": true,
  "inline_extras": true,
  "emoji": true,
  "toc_marker": true,
  "toc_depth": [
    2,
    3
  ],
  "math": {
    "enabled": true,
    "max_length": 4000,
    "macros": {}
  },
  "llms": {
    "enabled": true,
    "full": "auto",
    "max_full_bytes": 2000000
  },
  "backlinks": true,
  "edit_url": "",
  "git_dates": false,
  "tags": true,
  "lightbox": true,
  "max_highlight_bytes": 262144,
  "max_front_matter_bytes": 262144,
  "max_diagnostics_shown": 200,
  "frontmatter": {
    "parser": "builtin"
  },
  "attr_lists": true,
  "attr_allowlist": [
    "id",
    "class",
    "title",
    "lang",
    "dir",
    "width",
    "height",
    "loading",
    "decoding",
    "align",
    "target",
    "rel",
    "data-*",
    "aria-*"
  ],
  "nav": null,
  "head_html": "",
  "body_end_html": "",
  "templates_dir": "",
  "extra_css": [],
  "extra_js": [],
  "extension_allow_remote": false,
  "csp": false,
  "copy_markdown": false,
  "copy_markdown_max_pages": 2000,
  "copy_prompt_in_markdown": false,
  "prompt_max_bytes": 65536,
  "build_date": "",
  "site_id": "",
  "interactive_tasks": "opt-in",
  "glossary": "",
  "tables": {
    "sortable_max_rows": 5000
  },
  "code_notation": {
    "markers": true,
    "notes": true
  },
  "design_system": {
    "contrast_policy": "info",
    "export": false,
    "pairs": []
  },
  "widgets": {
    "enabled": "auto",
    "max_per_page": 20,
    "max_source_kb": 128,
    "state_max_kb": 32,
    "export_max_kb": 256,
    "height_min": 120,
    "height_max": 1200
  },
  "charts": {
    "max_points": 5000,
    "max_per_page": 200
  },
  "inline_svg": {
    "enabled": true,
    "max_kb": 256,
    "trust": false
  },
  "artifacts": {
    "enabled": "auto",
    "paths": [],
    "mode": "embed",
    "trust": false,
    "sandbox": [
      "allow-scripts",
      "allow-popups",
      "allow-popups-to-escape-sandbox",
      "allow-forms",
      "allow-downloads",
      "allow-modals",
      "allow-top-navigation-by-user-activation"
    ],
    "inject": [],
    "max_bytes": 5000000,
    "height": "80vh"
  },
  "gallery": {
    "default_group": "tag",
    "backlinks_from_galleries": false
  },
  "search": {
    "enabled": true,
    "body_chars": 6000,
    "max_index_bytes": 0,
    "shard_threshold_bytes": 400000,
    "fuzzy": true,
    "stemming": true
  },
  "theme": {
    "default_mode": "system",
    "accent_color": "#7c3aed",
    "accent_color_dark": "#a78bfa",
    "code_theme_light": "default",
    "code_theme_dark": "github-dark",
    "light": {
      "bg_primary": "#ffffff",
      "bg_sidebar": "#f8fafc",
      "text_primary": "#0f172a"
    },
    "dark": {
      "bg_primary": "#0b0f19",
      "bg_sidebar": "#111827",
      "text_primary": "#f1f5f9"
    },
    "font_sans": "system-ui, -apple-system, sans-serif",
    "font_mono": "'JetBrains Mono', 'Fira Code', monospace"
  }
}
```

## Key Reference

- `site_url`: Deployed base URL (for example `"https://user.github.io/repo/"`). Enables `<link rel="canonical">`, `og:url`, `og:image`, `sitemap.xml`, `robots.txt`, and `site_url`-rooted `404.html` chrome. Normalized to a trailing slash; must be `http://` or `https://` when non-empty. See [Publishing](./publishing.md).
- `lang`: Default BCP-47 language tag on `<html lang>` (`"en"` default; overridden per page by front matter `lang`). Subtags `ar`, `he`, `fa`, `ur`, `ps`, `sd`, `yi` automatically set `dir="rtl"`.
- `favicon`: Optional emoji (inlined as a percent-encoded SVG data URI), local image path under `docs_dir` (copied to `assets/` with `MD2S002` warning if missing), or `http(s)://`/`data:` URL.
- `description`: Site-wide fallback `<meta name="description">` and `og:description` when a page defines neither front-matter `description` nor an extractable body paragraph after H1.
- `social_image`: Site-wide fallback image path or URL for `og:image` and `twitter:card` when `site_url` is set (overridden per page by front-matter `image`).
- `nojekyll`: Emit an empty `.nojekyll` file in the output root (`true` default) for GitHub Pages compatibility.
- `repo_root`: `"auto"` walks upward from the config directory to the nearest ancestor containing `.git` (falling back to the config directory).
- `exclude`: Glob patterns matched against POSIX paths relative to `docs_dir` (e.g. `["prompts/**", "*.tmp.md"]`). Dot-directories, `.git`, `node_modules`, `.venv`, `__pycache__`, and `output_dir` are always excluded.
- `link_style`: `"auto"` (default) resolves extensionless links (`/guide/quick-start`), `.html`/`.htm` links (`/guide/tooling.html`), dotted filenames (`/api/v1.2`), and trailing-`/` directory links (`/guide/`) in addition to explicit `.md` files. Set to `"strict"` to enforce v0.2 explicit `.md` and directory-`/` resolution only.
- `url_prefix`: Site base path prefix (for example `"/docs"` or `"v2"`) stripped once on a segment boundary from leading-`/` local links during resolution.
- `link_map`: Prefix-rewrite dictionary mapping externalized or relocated URL prefixes (for example `{"../std/": "https://doc.rust-lang.org/std/"}`) to replacement URLs, matched longest-prefix-first with `#anchor` and `?query` preserved.
- `link_ignore`: List of POSIX glob patterns for intentionally unbuilt local targets that should stay untouched in rendered HTML without emitting `MD2S001`/`MD2S002`.
- `ignore`: List of diagnostic suppression objects `{"code": "MD2S005", "file": "plugins/**", "target": "#config.*", "reason": "..."}` (`file` and `target` are optional globs; `reason` is required). Matched diagnostics stay visible in JSON as `"level": "info"` with `"suppressed": true`; unused or reason-missing rules emit `MD2S022`.
- `baseline`: Path to a deterministic baseline JSON file (for example `"md2site-baseline.json"`, resolved inside `repo_root`) used by `check --baseline` and `build --strict`. See [Adopting md2site](./adopting.md).
- `external_check`: Settings for the opt-in `md2site check --external` link checker (see [Checking links](./checking-links.md)): `timeout` seconds per request (1–120, default 10), `concurrency` worker threads (1–32, default 8), `retries` for timeouts/5xx/connection errors (0–5, default 1), `ttl_hours` cache lifetime (default 168; 0 disables reuse), `per_host` max in-flight requests per host (1–8, default 2), and `ignore`, a list of globs matched against the normalized URL (fragment removed) or its bare host name (for example `["https://flaky.example.com/**", "*.example.org"]`; `*` does not cross `/`, use `**`). Nothing here has any effect unless `--external` is passed.
- `mdx`: When `true` (default), scans and builds `.mdx` files using bounded MDX-lite preprocessing (strips top-level ESM `import`/`export`, converts Docusaurus `<Tabs>`/`<TabItem>` to accessible tabs, renders unknown components as `mdx-component` placeholders, leaves `{expression}` literal, and emits one `MD2S016` `info` summary per modified `.mdx` file). Set to `false` to skip `.mdx` files with a summary notice.
- `foreign_syntax_warnings`: When `true` (default), scans non-code regions during build and emits at most one `MD2S016` `info` diagnostic per page per detected foreign syntax family (Liquid, Hugo shortcodes, unexpanded mdBook directives, ESM/JSX in `.md`, MyST/Sphinx, Docsify/Kramdown).
- `includes`: Object `{"enabled": true, "max_depth": 8, "max_bytes": 1000000, "roots": ["file", "docs", "repo"]}` enabling build-time expansion of `{{#include path[:range|anchor]}}`, `{{#rustdoc_include ...}}`, `{{#playground ...}}`, and `--8<-- "path[:range]"` with root confinement, cycle/depth/byte caps (`MD2S017`), and diagnostic line remapping `(via path:line)`.
- `redirects`: Object `{"enabled": true, "formats": ["html"]}` controlling emission of static HTML `<meta http-equiv="refresh">` redirect stubs and/or Netlify/Cloudflare Pages `_redirects` rules for declared `permalink`, `url`, `slug`, `aliases`, and `redirect_from` front matter (supports `"html"` and `"netlify"`).
- `cache`: Object `{"enabled": true, "dir": ".md2site-cache"}` enabling the warm incremental build cache stored inside `output_dir` (always excluded from `clean_stale_files`, dev server serving, and search/output assets). Set `enabled: false` (or pass `--no-cache`) to force cold builds, and run `md2site clean` to remove both build outputs and `.md2site-cache`.
- `jobs`: Positive integer worker count or `"auto"` controlling optional spawn-safe multiprocessing (`1` default). Builds with at least `200` parse/render misses parallelize Stage A/B across worker processes while preserving byte-identical output and deterministic diagnostics; single-process builds (`jobs: 1`) remain the default because process-pool startup adds overhead on smaller sites.
- `source_link_mode`: One of `relative`, `editor`, `remote`, or `auto`. See [Link Resolution](./link-resolution.md#source-file-link-modes).
- `autolink_code_paths`: When `true`, inline code spans like `` `src/server.py:42` `` automatically link if the file exists under `repo_root`.
- `obsidian`: When `true` (`false` default), enables Obsidian vault dialect features: note/section/block transclusion (`![[Note]]`, `![[Note#Section]]`, `![[Note#^blockid]]`), media/attachment embeds with optional sizes (`![[img.png|300x200]]`), trailing block IDs (`^blk1`), inline nested `#tag` links, `%%comments%%`, foldable callouts (`> [!note]-` / `> [!tip]+`), and `.canvas`/`dataview`/`tasks` info notices.
- `html_policy` (`"allow"` default; legacy alias `allow_html`): Controls Markdown-authored raw HTML handling. `"allow"` passes raw HTML through unchanged (`allow_html: true`), `"escape"` escapes all raw HTML as text (`allow_html: false`), and `"sanitize"` filters Markdown-authored raw HTML through a strict element/attribute/URL allowlist while emitting one `MD2S021` `info` diagnostic per page for dropped constructs. See [Security & Sanitization](./security.md).
- `linkify`: Autolink bare `http://`, `https://`, `www.` (to `https://`), and email addresses outside code/links (`true` default).
- `inline_extras`: Enable `==mark==`, `~sub~`, and `^sup^` (`true` default).
- `emoji`: Replace built-in `:shortcode:` markers outside code with Unicode emoji (`true` default).
- `toc_marker` / `toc_depth`: Expand standalone `[TOC]` (and fallback `[[toc]]`) into `<nav class="toc-inline">` containing headings whose level is listed in `toc_depth` (`true` and `[2, 3]` by default).
- `math`: Object `{enabled, max_length, macros}` enabling TeX math (`$...$`, `$$...$$`, `\(...\)`, `\[...\]`, ```` ```math ````) rendered client-side via vendored KaTeX MathML (`true`, `4000`, `{}` by default). Formulas longer than `max_length` stay literal text with `MD2S014`.
- `llms`: Object `{enabled, full, max_full_bytes}` generating `llms.txt` (`llmstxt.org`), optional `llms-full.txt` (`"auto"` emits when UTF-8 byte size `<= max_full_bytes`, `2000000` default; or `true`/`false`), and front-matter-stripped `<page>.md` copies (excluding drafts, `hidden`, synthetic dir indexes, and `llms: false` pages).
- `backlinks`: Emit inbound backlinks panel at the bottom of articles (`true` default; capped inline + `<details>`).
- `edit_url`: Optional URL template containing `{path}` (e.g. `"https://github.com/org/repo/edit/main/{path}"`). Derived automatically from `remote_repo_url`/`remote_branch` when unset; hidden per page with front matter `edit: false`.
- `git_dates`: Run a single streaming `git log` pass on build (`false` default) to populate article footer `<time>` and `sitemap.xml` `<lastmod>` when `updated`/`date` are omitted.
- `tags` / `lightbox`: Enable clickable tag chips plus `tags/index.html` & `tags/<slug>.html` generation (`true` default), and native `<dialog>` image zoom preview (`true` default; opt out with `.no-lightbox`).
- `max_highlight_bytes`: Maximum UTF-8 byte size for an individual fenced code block to receive Pygments highlighting (default `262144`, i.e. 256 KiB; `0` disables the limit). Oversized fences fall back to escaped `<pre><code>` blocks.
- `max_front_matter_bytes`: Maximum UTF-8 byte size scanned line-by-line for opening YAML front matter before emitting `MD2S009` and stopping (`262144` default; `0` disables the cap).
- `max_diagnostics_shown`: Maximum distinct diagnostic groups printed per diagnostic code in terminal output (`200` default; `0` shows all). `--json` output is always complete and untruncated.
- `frontmatter`: Object `{"parser": "builtin"}` selecting `"builtin"` (dependency-free bounded YAML subset + stdlib `tomllib` for `+++`) or `"auto"` (uses `yaml.safe_load` when optional `md2site-cli[yaml]` is installed, falling back to `"builtin"`). See [Front Matter](./frontmatter.md).
- `attr_lists` / `attr_allowlist`: Enable safe Pandoc/kramdown-style attribute lists (`{ #id .cls key=val }` and `{: ... }`, `true` default) filtered through `attr_allowlist` (`id`, `class`, `title`, `lang`, `dir`, `width`, `height`, `loading`, `decoding`, `align`, `target`, `rel`, `data-*`, `aria-*`). Unsafe attributes (`style`, `on*`, `srcdoc`, `href`, `src`, `formaction`, `action`, `xmlns*`, `xlink:href`, `form`, `background`, `poster`) are always blocked and emit `MD2S021`. See [Markdown Extensions](./markdown-extensions.md#attribute-lists).
- `nav_mode`: Sidebar navigation mode: `"auto"` (windowed above `nav_window_threshold`), `"full"`, or `"windowed"`. When windowed, each page renders only root/ancestor/current/sibling entries, emits synthetic directory index pages where missing, and hydrates deeper subtrees lazily via `assets/nav-tree.js` + `assets/nav-data.js`.
- `nav_window_threshold` / `nav_sibling_limit`: Page count threshold before `"auto"` switches to windowed nav (`150` default) and max siblings rendered inline per directory before truncating with a synthetic `"N more pages..."` directory link (`50` default).
- `nav_from`: Navigation auto-discovery / importer mode (`"auto"` default): searches `mkdocs.yml`/`mkdocs.yaml` -> `SUMMARY.md` -> `_sidebar.md` -> directory order. Set to `"mkdocs"`, `"summary"`, `"sidebar"`, or `"none"`. Overridden by explicit `nav`. See [Navigation & Importing](./navigation.md).
- `nav_unlisted`: Handling for visible pages omitted from an imported navigation file (`"append"` groups them under a collapsed **Other pages** tree; `"hide"` omits them from the sidebar while still building and indexing them).
- `search.max_index_bytes`: Optional UTF-8 byte budget for the search index (`0` = unlimited). When exceeded, bodies trim fairly across pages while preserving titles, URLs, and headings first.
- `search.shard_threshold_bytes`: Search payload threshold (`400000` bytes default; `0` disables sharding). Above this size, builds emit lightweight `assets/search-index-meta.js` (titles, URLs, headings, tags, aliases, keywords, in-degree) plus ~200 KB `assets/search-body-N.js` shards loaded lazily via `<script>` tags cleanly from `file://`.
- `search.fuzzy` / `search.stemming`: Enable bounded Damerau–Levenshtein typo tolerance against title/heading/tag/alias vocabulary (`true` default) and conservative English suffix stemming (`true` default; never applied to CJK or tokens containing digits). See [Search & Mermaid](./search-and-mermaid.md).
- `nav`: Optional sidebar ordering override (`null` by default for automatic directory order). Entries can be page paths (`"index.md"`), trailing-slash folder names (`"guide/"`) for automatic subfolder expansion, or section objects (`{"label": "Reference", "page": "cli.md", "children": [...]}`). Pages omitted from explicit `nav` are still built and searchable. Missing nav targets emit an `MD2S001` warning.
- `head_html` / `body_end_html`: Opt-in HTML injected before `</head>` / `</body>` (inline string or `@path/to/file.html` resolved relative to the config file). Intended for trusted site owners; bypasses `html_policy`.
- `extra_css` / `extra_js` / `extension_allow_remote`: Lists of local CSS/JS files (copied to `assets/extra/` and linked after `custom.css` / as classic `defer` scripts before `</body>`). `http(s)://` URLs are rejected unless `"extension_allow_remote": true` is explicitly set (emits a warning that the zero-network offline principle no longer holds).
- `templates_dir`: Optional directory of Jinja2 template overrides matching built-in relative paths (`base.html`, `page.html`, `landing.html`, `404.html`, `partials/header.html`, `partials/footer.html`, `partials/breadcrumbs.html`, `partials/nav.html`, `partials/prevnext.html`, `partials/toc.html`). Validated with `StrictUndefined` and required-block checks during `md2site check`.
- `csp`: Emit a strict per-page `<meta http-equiv="Content-Security-Policy">` tag (`false` default) hashing `md2site`'s inline theme and KaTeX macro blocks (`style-src` widens to `'self' 'unsafe-inline'` only on pages containing Mermaid diagrams). See [Security & Sanitization](./security.md#content-security-policy-csp-true).
- `copy_markdown` / `copy_markdown_max_pages` / `copy_prompt_in_markdown`: Enable a per-page **Copy as Markdown** button lazily loading `assets/md/<page>.html.js` (`false` default for existing sites, `true` in `md2site init`; disabled above `2000` pages with an `info` notice; `copy_prompt_in_markdown: false` by default). See [Provenance & Copy as Markdown](./provenance.md).
- `prompt_max_bytes` / `build_date`: Byte cap (`65536` default) for front-matter `prompt:` panels (`MD2S021` on truncation), and deterministic ISO `build_date` (falling back to `SOURCE_DATE_EPOCH`) for `stale_after` checks (`MD2S026`).
- `site_id` / `interactive_tasks` / `glossary` / `tables`: Stable `site_id` namespace for `localStorage` (auto-hashed from `site_title` + `site_url` when empty), `interactive_tasks` mode (`"opt-in"` / `"all"` / `"off"`), `glossary` Markdown page path for site-wide `<abbr>` expansion, and `tables.sortable_max_rows` (`5000` default).
- `code_notation`: `{"markers": true, "notes": true}` enabling per-line `[!code ...]` markers and `(N)` numbered note annotations on code fences (see [Markdown Extensions](./markdown-extensions.md#code-annotations)).
- `mermaid_interactive`: `true` (default) enabling build-time Mermaid `click` link resolution and `mermaid notes` definition lists while keeping `securityLevel: "strict"` (see [Search & Mermaid](./search-and-mermaid.md)).
- `design_system`: `{"contrast_policy": "info", "export": false, "pairs": []}` controlling `MD2S028` contrast linting (`off`/`info`/`warn`), unconditional `assets/design-tokens.{json,css}` exports, and extra `{fg, bg, min}` pairs (see [Design System](./design-system.md)).
- `widgets`: `{"enabled": "auto", "max_per_page": 20, "max_source_kb": 128, "state_max_kb": 32, "export_max_kb": 256, "height_min": 120, "height_max": 1200}` controlling experimental sandboxed `widget` fences (see [Widgets](./widgets.md) and [Widget Threat Model](./threat-model.md)).

Unknown keys emit a warning; invalid types or enum values exit with code `2`.
