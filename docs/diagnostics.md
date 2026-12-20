---
title: Diagnostics Reference
order: 8
---

# Diagnostics Reference

Generated from [`diagnostics_catalog.py`](../src/md2site/diagnostics_catalog.py) — the single source of truth for all diagnostic codes.

Run `md2site explain <CODE>` for terminal help or `md2site check --suggest-patch` for high-confidence automatic link fixes.

## Summary Table

| Code | Title | Level | Auto-fixable | Since |
|---|---|---|---|---|
| [`MD2S001`](#md2s001) | Broken Markdown link | `warning` | yes | 0.1.0 |
| [`MD2S002`](#md2s002) | Broken file or asset link | `warning` | yes | 0.1.0 |
| [`MD2S003`](#md2s003) | Ambiguous wikilink | `warning` | no | 0.1.0 |
| [`MD2S004`](#md2s004) | Unresolved wikilink | `warning` | no | 0.1.0 |
| [`MD2S005`](#md2s005) | Broken heading anchor | `warning` | yes | 0.1.0 |
| [`MD2S006`](#md2s006) | Filename case mismatch | `warning` | yes | 0.1.0 |
| [`MD2S007`](#md2s007) | Target escapes repo_root | `warning` | no | 0.1.0 |
| [`MD2S008`](#md2s008) | Output path collision | `warning` | no | 0.1.0 |
| [`MD2S009`](#md2s009) | Invalid front matter or UTF-8 | `warning` | no | 0.1.0 |
| [`MD2S010`](#md2s010) | Remote URL missing for source links | `warning` | no | 0.1.0 |
| [`MD2S011`](#md2s011) | Cross-filesystem repo link fallback | `warning` | no | 0.2.0 |
| [`MD2S012`](#md2s012) | Ambiguous clean link | `warning` | no | 0.3.0 |
| [`MD2S013`](#md2s013) | Duplicate explicit heading ID | `warning` | no | 0.3.0 |
| [`MD2S014`](#md2s014) | Math expression exceeds max_length | `warning` | no | 0.3.0 |
| [`MD2S015`](#md2s015) | Unterminated container or nesting limit | `warning` | no | 0.3.0 |
| [`MD2S016`](#md2s016) | Skipped non-Markdown files | `info` | no | 0.4.0 |
| [`MD2S017`](#md2s017) | Include error | `warning` | no | 0.4.0 |
| [`MD2S018`](#md2s018) | External link problem | `warning` | yes | 0.4.0 |
| [`MD2S019`](#md2s019) | Alias or redirect collision | `warning` | no | 0.4.0 |
| [`MD2S020`](#md2s020) | Navigation-import entry not found | `warning` | no | 0.4.0 |
| [`MD2S021`](#md2s021) | Dropped disallowed attribute or raw HTML | `info` | no | 0.4.0 |
| [`MD2S022`](#md2s022) | Stale or invalid suppression / baseline | `info` | no | 0.4.0 |
| [`MD2S023`](#md2s023) | Remote resource reference | `info` | no | 0.5.0 |
| [`MD2S024`](#md2s024) | Chart configuration or data error | `warning` | no | 0.5.0 |
| [`MD2S025`](#md2s025) | Component misuse | `warning` | no | 0.5.0 |
| [`MD2S026`](#md2s026) | Stale page | `info` | no | 0.5.0 |
| [`MD2S027`](#md2s027) | HTML asset or skipped artifact | `info` | no | 0.5.0 |
| [`MD2S028`](#md2s028) | Low theme token contrast | `info` | no | 0.6.0 |
| [`MD2S029`](#md2s029) | Widget error | `warning` | no | 0.6.0 |
| [`MD2S030`](#md2s030) | Interactive feature disabled or advisory | `info` | no | 0.6.0 |
| [`MD2S031`](#md2s031) | Deprecated configuration key or value | `info` | no | 0.6.0 |

## Details

### MD2S001 {#md2s001}

**Broken Markdown link** (`warning`, since `0.1.0`, auto-fixable: `true`)

- **Cause:** A Markdown link targets a `.md` page, clean-link path, directory index, or explicit `nav` entry that does not exist under `docs_dir`.
- **Example:** `[Setup](./setp.md)`
- **Fix:** Update the link destination to an existing page (check `suggestion`), or create the missing Markdown file.

### MD2S002 {#md2s002}

**Broken file or asset link** (`warning`, since `0.1.0`, auto-fixable: `true`)

- **Cause:** A Markdown link, embed, or config `favicon` references a local asset or repository file that cannot be found on disk.
- **Example:** `![Diagram](./assets/archtecture.png)`
- **Fix:** Correct the relative file/asset path (check `suggestion`) or add the missing file.

### MD2S003 {#md2s003}

**Ambiguous wikilink** (`warning`, since `0.1.0`, auto-fixable: `false`)

- **Cause:** A `[[wikilink]]` matches multiple pages with the same filename, title, or alias; md2site selected the nearest match in the directory tree.
- **Example:** `[[Overview]]`
- **Fix:** Qualify the wikilink with its folder path (for example `[[guide/Overview]]`).

### MD2S004 {#md2s004}

**Unresolved wikilink** (`warning`, since `0.1.0`, auto-fixable: `false`)

- **Cause:** A `[[wikilink]]` or `![[embed]]` does not match any page filename, title, alias, or asset under `docs_dir`.
- **Example:** `[[Missing Note]]`
- **Fix:** Create the target page or asset, or correct the wikilink spelling.

### MD2S005 {#md2s005}

**Broken heading anchor** (`warning`, since `0.1.0`, auto-fixable: `true`)

- **Cause:** A link `#fragment` does not match any heading slug or explicit `{#id}` on the target (or current) page.
- **Example:** `[Install](./setup.md#instal)`
- **Fix:** Match the target heading's generated slug or explicit `{#id}` (check `suggestion`).

### MD2S006 {#md2s006}

**Filename case mismatch** (`warning`, since `0.1.0`, auto-fixable: `true`)

- **Cause:** A local link matches a file only case-insensitively, which can appear to work on macOS/Windows but fails on Linux and case-sensitive static hosts.
- **Example:** `[Guide](./Guide.md)`
- **Fix:** Match the exact filename and directory casing on disk (check `suggestion`).

### MD2S007 {#md2s007}

**Target escapes repo_root** (`warning`, since `0.1.0`, auto-fixable: `false`)

- **Cause:** A relative link climbs outside `repo_root`, so it cannot be resolved safely inside the repository.
- **Example:** `[Secret](../../../etc/passwd)`
- **Fix:** Keep relative links inside `repo_root`, or configure `repo_root` or an `https://` URL.

### MD2S008 {#md2s008}

**Output path collision** (`warning`, since `0.1.0`, auto-fixable: `false`)

- **Cause:** Two source pages or assets map to the same output path (such as sibling `index.md` and `README.md`, Unicode NFC/NFD twins, or colliding asset paths).
- **Example:** `guide/index.md + guide/README.md`
- **Fix:** Rename or remove one of the colliding files so every output path is unique.

### MD2S009 {#md2s009}

**Invalid front matter or UTF-8** (`warning`, since `0.1.0`, auto-fixable: `false`)

- **Cause:** Opening YAML front matter is unclosed, exceeds `max_front_matter_bytes`, uses unsupported YAML syntax, has invalid field types, or contains non-UTF-8 bytes.
- **Example:** `---\ntitle: [unclosed\n---`
- **Fix:** Fix the YAML front-matter delimiters/subset syntax (`key: value`, lists) and UTF-8 encoding.

### MD2S010 {#md2s010}

**Remote URL missing for source links** (`warning`, since `0.1.0`, auto-fixable: `false`)

- **Cause:** `source_link_mode` is `remote` or `auto` with links pointing outside `docs_dir`, but `remote_repo_url` is not configured.
- **Example:** `source_link_mode: "remote", remote_repo_url: ""`
- **Fix:** Set `remote_repo_url` in `md2site.config.json`, or switch `source_link_mode` to `relative`.

### MD2S011 {#md2s011}

**Cross-filesystem repo link fallback** (`warning`, since `0.2.0`, auto-fixable: `false`)

- **Cause:** `output_dir` is on a different drive or filesystem from `repo_root`, so relative links to repo files fell back to `remote_repo_url` or `file:///` URIs.
- **Example:** `md2site build docs --out D:\site`
- **Fix:** Pass `--mode remote` with `remote_repo_url` set, or keep `output_dir` on the same drive.

### MD2S012 {#md2s012}

**Ambiguous clean link** (`warning`, since `0.3.0`, auto-fixable: `false`)

- **Cause:** An extensionless clean link matches both `<name>.md` and `<name>/index.md`; `<name>.md` takes precedence.
- **Example:** `[Guide](/guide)`
- **Fix:** Link explicitly to `./guide.md` or `./guide/` to remove ambiguity.

### MD2S013 {#md2s013}

**Duplicate explicit heading ID** (`warning`, since `0.3.0`, auto-fixable: `false`)

- **Cause:** The same explicit `{#id}` was declared on multiple headings on a single page; the first keeps the ID and later duplicates receive automatic slugs.
- **Example:** `## Setup {#cfg}\n## Advanced {#cfg}`
- **Fix:** Assign a distinct `{#id}` to each heading on the page.

### MD2S014 {#md2s014}

**Math expression exceeds max_length** (`warning`, since `0.3.0`, auto-fixable: `false`)

- **Cause:** A TeX math block or inline span exceeds `math.max_length`, so md2site left it as escaped literal text instead of sending it to KaTeX.
- **Example:** `$... (> 4000 chars) ...$`
- **Fix:** Split or shorten the expression, or increase `math.max_length` in config.

### MD2S015 {#md2s015}

**Unterminated container or nesting limit** (`warning`, since `0.3.0`, auto-fixable: `false`)

- **Cause:** A `:::` container reached end-of-file without a matching closing `:::` line, or block container nesting exceeded the depth cap.
- **Example:** `::: warning\nUnclosed container body`
- **Fix:** Add a closing `:::` line for every opened container and keep nesting bounded.

### MD2S016 {#md2s016}

**Skipped non-Markdown files** (`info`, since `0.4.0`, auto-fixable: `false`)

- **Cause:** Files with doc-like extensions such as `.mdx`, `.rst`, `.adoc`, or `.txt` were found under `docs_dir` and skipped rather than rendered as HTML pages.
- **Example:** `89 .mdx files were not built`
- **Fix:** Convert files to `.md` or add them to `exclude` if intentionally omitted.

### MD2S017 {#md2s017}

**Include error** (`warning`, since `0.4.0`, auto-fixable: `false`)

- **Cause:** An `{{#include}}`, `{{#rustdoc_include}}`, `{{#playground}}`, or `--8<--` directive targeted a missing file, invalid range or anchor, path escaping `repo_root`, exceeded depth or byte limits, or formed an include cycle.
- **Example:** `{{#include snippets/missing.rs}}`
- **Fix:** Fix the include path, line range, or `ANCHOR:` name, keep includes inside allowed roots, and break cycles or raise `includes.max_depth` / `includes.max_bytes`.

### MD2S018 {#md2s018}

**External link problem** (`warning`, since `0.4.0`, auto-fixable: `true`)

- **Cause:** `md2site check --external` found an `http(s)` link that returned 404/410 or another error status, timed out, failed DNS or TLS, looped, or redirected permanently (`info`), or could not be verified (401/403/429, private address; `info`).
- **Example:** `[Docs](https://example.com/gone)`
- **Fix:** Update the URL (check `suggestion` for permanent redirects; safe ones are applied by `md2site fix --external --write`), remove the link, or add it to `external_check.ignore`.

### MD2S019 {#md2s019}

**Alias or redirect collision** (`warning`, since `0.4.0`, auto-fixable: `false`)

- **Cause:** Multiple pages declare the same `permalink`, `slug`, `url`, `aliases`, or `redirect_from` path, or a declared alias collides with an existing page's output URL.
- **Example:** `permalink: /docs/setup/ declared by two pages`
- **Fix:** Assign unique alias/permalink values or remove colliding `redirect_from` entries.

### MD2S020 {#md2s020}

**Navigation-import entry not found** (`warning`, since `0.4.0`, auto-fixable: `false`)

- **Cause:** An imported navigation entry in `SUMMARY.md`, `mkdocs.yml`, or `_sidebar.md` pointed to a page that does not exist (or was a draft/duplicate/malformed entry).
- **Example:** `- Ghost: ghost.md`
- **Fix:** Update the target path in your navigation file (check `suggestion`), create the missing Markdown page, or remove the stale nav entry.

### MD2S021 {#md2s021}

**Dropped disallowed attribute or raw HTML** (`info`, since `0.4.0`, auto-fixable: `false`)

- **Cause:** An attribute list contained an attribute blocked by `attr_allowlist`, or raw HTML authored in Markdown contained disallowed elements, event handlers, inline `style`, or unsafe URLs under `html_policy: "sanitize"`.
- **Example:** `[Link](page.md){ onclick="alert(1)" } or <script>…</script>`
- **Fix:** Remove unsafe attributes/elements, add safe attribute names to `attr_allowlist`, or switch `html_policy` if raw HTML is intentionally trusted.

### MD2S022 {#md2s022}

**Stale or invalid suppression / baseline** (`info`, since `0.4.0`, auto-fixable: `false`)

- **Cause:** An entry in config `ignore` matches no diagnostics or lacks a `reason`, an inline `<!-- md2site-ignore-start -->`/`-end` comment is unmatched, or an entry in `md2site-baseline.json` no longer matches any emitted diagnostic.
- **Example:** `Unused ignore rule for MD2S005 in md2site.config.json`
- **Fix:** Remove stale `ignore` entries, add a non-empty `reason`, pair `-start`/`-end` comments, or run `md2site check --update-baseline` to refresh the baseline.

### MD2S023 {#md2s023}

**Remote resource reference** (`info`, since `0.5.0`, auto-fixable: `false`)

- **Cause:** A page or HTML artifact includes a `<script>`, `<link>`, `<img>`, or `<iframe>` pointing to a remote host, which will not load offline.
- **Example:** `<link rel="stylesheet" href="https://cdn.example.com/app.css">`
- **Fix:** Vendor or copy the resource into `docs/` and reference it with a relative path.

### MD2S024 {#md2s024}

**Chart configuration or data error** (`warning`, since `0.5.0`, auto-fixable: `false`)

- **Cause:** A ```` ```chart ```` fenced block specifies an unknown chart type, contains non-numeric data values, is malformed CSV/JSON, or exceeds `charts.max_points`.
- **Example:** ````chart type=bar\nlabel,val\nA,not-a-number\n````
- **Fix:** Use a supported chart type (`bar`, `hbar`, `line`, `sparkline`) with valid numeric data.

### MD2S025 {#md2s025}

**Component misuse** (`warning`, since `0.5.0`, auto-fixable: `false`)

- **Cause:** A component container (`::: tldr`, `::: steps`, `::: compare`, `::: timeline`, `::: cards`, `::: stats`, or `::: gallery`) is empty or lacks the expected inner structure.
- **Example:** `::: steps\nNot an ordered list\n:::`
- **Fix:** Match the component's documented Markdown structure (see `md2site components`).

### MD2S026 {#md2s026}

**Stale page** (`info`, since `0.5.0`, auto-fixable: `false`)

- **Cause:** A page declares both `generated_at` and `stale_after` (days) in front matter, and `build_date` (or `SOURCE_DATE_EPOCH`) is older than `generated_at + stale_after`.
- **Example:** `generated_at: 2025-01-01\nstale_after: 30`
- **Fix:** Review and refresh the page content, then update `generated_at`.

### MD2S027 {#md2s027}

**HTML asset or skipped artifact** (`info`, since `0.5.0`, auto-fixable: `false`)

- **Cause:** One or more `.html` files in `docs/` were not selected as artifact pages (kept as plain assets), or a selected artifact was skipped because it exceeded `artifacts.max_bytes` or failed parsing.
- **Example:** `docs/plain.html (not under artifacts.paths and no md2site:artifact meta)`
- **Fix:** Add the path to `artifacts.paths` or `<meta name="md2site:artifact" content="true">`.

### MD2S028 {#md2s028}

**Low theme token contrast** (`info`, since `0.6.0`, auto-fixable: `false`)

- **Cause:** A theme token foreground/background pair (from `theme.*`, `custom.css`, `extra_css`, or `design_system.pairs`) falls below the required WCAG contrast ratio (4.5:1 for text, 3.0:1 for graphics/borders).
- **Example:** `text-primary/bg-primary in dark mode: 3.12:1 < 4.50:1`
- **Fix:** Use the suggested passing colour from the diagnostic message, or adjust `design_system.contrast_policy` (`off` / `info` / `warn`).

### MD2S029 {#md2s029}

**Widget error** (`warning`, since `0.6.0`, auto-fixable: `false`)

- **Cause:** A ```widget fence has an unknown/invalid parameter, height outside 120-1200 px, missing or oversized `src`, or a full HTML document instead of an HTML fragment.
- **Example:** ````widget height=9999 unknown=1`
- **Fix:** Fix the fence attributes and keep the widget body an HTML fragment within `widgets.max_source_kb`; use an HTML artifact page for full documents.

### MD2S030 {#md2s030}

**Interactive feature disabled or advisory** (`info`, since `0.6.0`, auto-fixable: `false`)

- **Cause:** Widgets are disabled by `widgets.enabled`, `html_policy` (`sanitize`/`escape`), or `csp: true`; or widget code/CSS uses an unsupported API (`localStorage`, `fetch`, `<form>` without `permissions=forms`, remote URL) or unresolvable CSS `var()`.
- **Example:** `fetch('/api') inside a ```widget block under html_policy: sanitize`
- **Fix:** Use the `md2site` widget SDK (`setState`/`export`) instead of storage/network APIs, or enable `html_policy: allow` if widgets are intentionally trusted.

### MD2S031 {#md2s031}

**Deprecated configuration key or value** (`info`, since `0.6.0`, auto-fixable: `false`)

- **Cause:** A configuration key or value in `md2site.config.json` is deprecated and will be removed in a future major release.
- **Example:** `{"allow_html": true} (replaced by html_policy)`
- **Fix:** Replace the deprecated key or value with the replacement named in the diagnostic.
