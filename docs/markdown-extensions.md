---
title: Markdown Extensions
order: 5
---

# Markdown Extensions

`md2site` builds on CommonMark with tables, task lists, footnotes, GitHub strikethrough (`<del>`), and built-in authoring extensions implemented with linear-time rules in [`ext_inline.py`](../src/md2site/ext_inline.py) and [`markdown.py`](../src/md2site/markdown.py).

## Bare-URL & Email Autolinks (`linkify`)

Enabled by default (`"linkify": true`). Plain `http://`, `https://`, `www.`, and email addresses outside code spans, fences, existing links, images, and raw HTML are converted to links:

```markdown
Visit https://example.com/docs?v=1 or www.example.org/guide or reach team@example.com.
```

- `www.` links emit `https://` URLs.
- Trailing punctuation (`?!.,:*_~'"`) and unbalanced trailing `)` are excluded automatically.
- Candidates longer than 2,000 characters stay literal text to keep parsing strictly bounded.

## Highlight, Subscript, & Superscript (`inline_extras`)

Enabled by default (`"inline_extras": true`):

```markdown
==highlighted== · H~2~O · x^2^ · ~~removed~~
```

- `==mark==` renders `<mark>mark</mark>` (whitespace immediately inside `== ==` stays literal).
- `~sub~` renders `<sub>sub</sub>` and `^sup^` renders `<sup>sup</sup>` without unescaped interior whitespace (`2 ~ 3 ~ x` stays literal).
- Escape any delimiter with a backslash (`\==`, `\~`, `\^`); `~~strike~~` renders `<del>strike</del>`.

## Emoji Shortcodes (`emoji`)

Enabled by default (`"emoji": true`). Built-in shortcodes (defined in [`emoji_data.py`](../src/md2site/emoji_data.py)) such as `:tada:`, `:rocket:`, `:warning:`, `:bulb:`, `:white_check_mark:`, `:fire:`, and `:+1:` render as Unicode emoji. Unknown shortcodes like `:not_an_emoji:` and inline/fenced code remain untouched.

## Definition Lists

Standard multi-definition lists render semantic `<dl>`, `<dt>`, and `<dd>` elements:

```markdown
Term
:   First definition.
:   Second definition with ==highlight==.
```

## Custom Heading IDs (`{#custom-id}`)

Append `{#custom-id}` at the end of any ATX or setext heading to override its anchor ID:

```markdown
## Installation Steps {#install}
```

- Allowed ID characters: Unicode letters/digits plus `_`, `-`, `:`, `.`.
- Explicit IDs are reserved before automatic slugs are generated so later headings with identical text (`## Installation Steps`) receive non-colliding slugs (`#installation-steps-1`).
- Repeating the same explicit `{#id}` on a single page emits warning `MD2S013` (first heading keeps the ID; later duplicates get automatic slugs).
- Escape with `\{#id}` to keep the marker literal.

## Inline Table of Contents (`[TOC]`)

Enabled by default (`"toc_marker": true`, `"toc_depth": [2, 3]`):

```markdown
[TOC]
```

A standalone paragraph containing `[TOC]` (case-insensitive) renders `<nav class="toc-inline" aria-label="Table of contents">` populated from headings whose level is in `toc_depth`, honoring explicit `{#id}` anchors. If `wikilinks` is enabled and no page named `toc` exists, standalone `[[toc]]` also expands into an inline TOC without emitting `MD2S004`.

## Code-Fence Metadata & Line Highlighting

Fenced code blocks support optional metadata on the info string:

````markdown
```python title="app.py" {1,3-4} showLineNumbers
def greet(name: str) -> str:
    msg = f"Hello, {name}"
    return msg
```
````

Supported attributes (unknown `key=value` tokens are ignored):

- **Language & attached highlight ranges:** `python` or `python{1,3}` sets `data-lang="python"`.
- **Title:** `title="app.py"` or `title='app.py'` adds `<div class="code-title">app.py</div>`.
- **Line highlights:** `{2,4-6}` or `hl_lines="2 4-6"` wraps matching lines in `<span class="hll">`. Out-of-bounds ranges are clamped to the block's actual line count.
- **Line numbers:** `showLineNumbers` enables line numbers (`data-line-numbers="true"`); `linenums="10"` sets the starting number (`data-line-start="10"`). Line numbers are rendered non-selectable and excluded when copying code.
- **Budget fallback:** Fences exceeding `max_highlight_bytes` fall back to plain `<pre><code>` while still honoring `title`, `hl_lines`, and line numbers.

## Admonitions (`!!!`, `???`, `???+`) & Containers (`:::`)

Implemented with linear-time block rules in [`ext_blocks.py`](../src/md2site/ext_blocks.py) sharing unified `.callout` HTML and CSS with GitHub alerts (`> [!NOTE]`):

```markdown
!!! tip "Deployment Tip"
    Use `md2site build --strict` in CI.

??? info "Collapsed Details"
    Hidden until expanded.

::: warning Watch Out
VitePress-style fenced container with auto-closed EOF diagnostic `MD2S015` if missing `:::`.
:::
```

- **Admonition modifiers:** `!!! type "Title"`, collapsible `???` (closed), `???+` (initially open), `inline` / `end` position modifiers, untitled `""` callouts, and 4-space indented nesting inside lists, blockquotes, fences, and callouts.
- **Type mapping:** Every callout emits `data-callout="<original-type>"` alongside its mapped `.callout-<kind>` class (`note`, `info`, `tip`, `important`, `warning`, `caution` — mapping aliases such as `hint`/`success`/`done` to `tip`, `question`/`faq`/`help` to `important`, `attention`/`caution` (admonition/container) to `warning`, and `danger`/`error`/`bug`/`fail` to `caution`; unknown types fall back to `note`).
- **Special containers:** `::: details [Title]` renders `<details class="callout">`, `::: v-pre` and `::: raw` render `<div class="container-raw">`, and `::: code-group` turns fenced code blocks with `[label]` markers (` ```sh [npm] `) into tabbed panels.
- **Safety bounds (`MD2S015`):** Unterminated `:::` containers emit `MD2S015` and auto-close cleanly at EOF; nesting beyond Markdown-It's block nesting bound emits one `MD2S015` warning and keeps deeper blocks as literal text without crashing or dropping content.

## Content Tabs (`=== "Label"`) & Code Groups (`::: code-group`)

Group consecutive `=== "Label"` blocks sharing indentation with 4-space indented bodies (fences, nested callouts, or nested tabs):

```markdown
=== "Linux"
    ```bash
    pip install md2site
    ```

=== "macOS"
    ```bash
    brew install md2site
    ```
```

- Renders ARIA tabs (`role="tablist"`, `role="tab"`, `role="tabpanel"`) with deterministic IDs derived from page path, group index, and label.
- Static HTML never sets `hidden`, so disabling JavaScript or printing shows every tab panel stacked cleanly with its `data-label` heading.
- Tab labels and panel contents are both indexed for full-text search.

## TeX Math (`math`)

Enabled by default (`math.enabled: true`, `math.max_length: 4000`):

- **Delimiters:** Inline `$E = mc^2$` and `\(...\)`; display `$$...$$`, `\[...\]`, and ```` ```math ```` fenced blocks.
- **Pandoc currency-safe rules:** Opening `$` must not be followed by whitespace; closing `$` must not be preceded by whitespace or followed by a digit (so `$5 and $10` stays literal); escape literal dollars with `\$`. Code spans, fenced code blocks, bare URLs, and HTML attributes stay untouched; unescaped `|` pipes inside table math (`$|x|$`) do not split GFM cells.
- **Bounded input (`MD2S014`):** Formulas longer than `math.max_length` render as literal text with diagnostic warning `MD2S014`.
- **Offline MathML rendering & fallback:** [`assets.py`](../src/md2site/assets.py) emits vendored `assets/vendor/katex.min.js` (`0.19.1`) and `assets/math-init.js` **only** when a site contains math, and only math-bearing pages load those scripts (`defer`). KaTeX renders in `output: "mathml"` mode so zero web fonts are required over `file://` and native `<math>` inherits theme colors in Chrome/Edge, Firefox, and Safari. With JavaScript disabled, expressions render in monospace pre-wrapped TeX source. TeX source is excluded from the full-text search body while heading TOC titles keep the plain TeX text.

## Attribute Lists (`attr_lists`) {#attribute-lists}

Enabled by default (`attr_lists: true`), supporting `{ #id .class key=val }` and `{: ... }` (bounded to 2 KB; all-or-nothing syntax; escape literal braces with `\{`):

- **Supported attachment positions:** ATX and setext headings (integrated with explicit ID reservation and duplicate `MD2S013` checks), inline immediately after links (`[Docs](guide.md){ .btn target="_blank" }`) or images (`![Logo](logo.png){ width=240 loading=lazy }`), paragraphs and tight/single-paragraph list items (`<li id="...">`), standalone lines after blocks (`blockquote`, lists, fenced code blocks as extra `.code-block` classes), and GFM tables (both standalone after a table and absorbed trailing `{: .cls }` rows).
- **Safe attributes & normalization:** Filtered through `attr_allowlist` (`id`, `class`, `title`, `lang`, `dir`, `width`, `height`, `loading`, `decoding`, `align`, `target`, `rel`, `data-*`, `aria-*`). `target="_blank"` merges `rel="noopener"`, and `align=left|right|center|justify` becomes `.md-align-<val>`.
- **Security fail-closed (`MD2S021`):** `style`, `on*` event handlers, `srcdoc`, `href`, `src`, `formaction`, `action`, `xmlns`, `xmlns:*`, `xlink:href`, `form`, `background`, and `poster` are always stripped regardless of `attr_allowlist`, emitting diagnostic [`MD2S021`](./diagnostics.md#md2s021).
- Attribute list text is excluded from heading slugs, inline TOCs, `extract_h1` page titles, and search text.

## MDX-Lite Support (`.mdx`)

Enabled by default (`mdx: true`), scanning `.mdx` files alongside `.md` and `.markdown` ( clean-link precedence: `.md` → `.mdx` → `.markdown`):

- **Top-level ESM stripping:** Leading/top-level `import` and `export` statements (single- and multi-line) outside code blocks are removed safely before Markdown parsing.
- **Docusaurus `<Tabs>` & `<TabItem>`:** Rendered to md2site's native accessible tab markup (`role="tablist"`, `role="tab"`, `role="tabpanel"`) with synchronized keyboard navigation and zero-JS fallback.
- **JSX comments & components:** `{/* ... */}` comments are removed preserving line numbers, custom JSX tags (such as `<Card title="x" />`) render safe `.mdx-component` placeholders with escaped `data-prop-*` attributes (`style`/`href`/`src`/`srcdoc`/`on*` stripped), intrinsic lowercase HTML passes through cleanly, and `{expr}` expressions stay literal.
- **Visibility (`MD2S016`):** Emits at most one [`MD2S016`](./diagnostics.md#md2s016) `info` notice per modified `.mdx` file. Set `"mdx": false` in config to skip `.mdx` files.

## Build-Time Includes (`includes`)

Enabled by default (`includes.enabled: true`, `max_depth: 8`, `max_bytes: 1000000`, `roots: ["file", "docs", "repo"]`):

- **Supported directives:**
  - `` `{{#include path[:range|anchor]}}` `` (mdBook full file, `:N`, `:N:M`, `:N:`, `::M`, and `ANCHOR: name` … `ANCHOR_END: name` blocks)
  - `` `{{#rustdoc_include ...}}` `` (additionally strips hidden `#` / `# ` lines)
  - `` `{{#playground ...}}` `` (strips optional flags like `editable`)
  - `` `--8<-- "path[:range]"` `` (PyMdown Snippets syntax)
- **Fences & caching:** Directives expand cleanly inside fenced code blocks (`` ```rust ``) as well as prose, and a per-build `IncludeCache` avoids re-reading shared snippets across pages.
- **Safety & diagnostics (`MD2S017`):** Path traversal and symlinks escaping `repo_root` / allowed `roots`, missing targets, malformed anchors/ranges, cycles, depth overflow, and per-include / per-page byte caps emit [`MD2S017`](./diagnostics.md#md2s017). Diagnostics originating inside an included snippet report the main page directive line alongside `(via path:line)`.

## Foreign Syntax Detection (`foreign_syntax_warnings`)

Enabled by default (`foreign_syntax_warnings: true`): during builds, md2site runs the same linear non-code detectors used by [`md2site doctor`](./adopting.md) across Liquid, Hugo shortcodes, unexpanded mdBook directives, ESM/JSX inside `.md`, MyST/Sphinx, and Docsify/Kramdown syntax, emitting at most one [`MD2S016`](./diagnostics.md#md2s016) `info` notice per page per detected family.

## Bracketed Spans & Badges {#badges}

Inline `[text]{.class #id}` produces `<span class="class" id="id">text</span>` when the braces hold a valid attribute list containing at least one `.class` or `#id` token (so `array[0]{x}` and `[just brackets]` stay literal). A `[text]` that matches a link reference definition remains a link. Unsafe attributes are stripped with [`MD2S021`](./diagnostics.md#md2s021).

Adding `.badge` produces a status pill `<span class="badge badge-VARIANT">text</span>` with variant `neutral` (default), `info`, `success`, `warning`, `danger`, or `accent` (any extra classes follow the variant). Always include descriptive text inside the badge rather than relying on colour alone.

## TL;DR Box {#tldr}

Use `::: tldr [Title]` (default title `TL;DR`) or front-matter `tldr: "..."` to render `<aside class="tldr" aria-label="TITLE"><p class="tldr-title">TITLE</p>...</aside>`. Front-matter `tldr:` is placed immediately after the page `<h1>` unless the body already contains a `::: tldr` container. Empty `::: tldr` containers emit [`MD2S025`](./diagnostics.md#md2s025). TL;DR text is included in search and used as the fallback meta description when `description:` is absent.

## Steps (`::: steps [open]`) {#steps}

Use `::: steps` (or `::: steps open` to expand all steps by default) with a single ordered list (`1. **Step title** \`path:line\``). Each item becomes a collapsible `<details class="step-details" id="step-N-slug">` with numbered badge, title, and resolved `file:line` chips (missing files emit [`MD2S002`](./diagnostics.md#md2s002)). Misuse (no ordered list or multiple lists) emits [`MD2S025`](./diagnostics.md#md2s025) and renders `<div class="component-fallback">`.

## Option Comparison (`::: compare [Title]`) {#compare}

Use `::: compare [Title]` with headings of a consistent level (`### Option`) to render a responsive `<div class="compare" data-columns="N">` grid. Add `{ .recommended }` to a heading to mark `<section class="compare-option" data-recommended="true">` with a visible **Recommended** pill and `aria-label`. A list immediately after a `**Pros**` or `**Cons**` paragraph wraps in `.compare-pros` / `.compare-cons`.

## Timeline (`::: timeline [Title]`) {#timeline}

Use `::: timeline [Title]` with a list where items begin with `**label**` and optional trailing `{ .danger | .success | .warning | .info }` severity classes. Valid ISO dates/datetimes render as `<time datetime="...">`.

## Sortable & Filterable Tables (`{ .sortable }`, `{ .filterable }`) {#sortable-tables}

Attach `{ .sortable }` (and optionally `{ .filterable }`) after a GFM table to add `data-sortable="true"`, `<th scope="col">` as the first attribute on header cells, and client-side stable sorting (numbers/units, ISO dates, dotted versions, and locale-insensitive text) plus a debounced row filter (`tables.sortable_max_rows: 5000`).

## Interactive Checklists (`{ .interactive }`) {#interactive-checklists}

Attach `{ .interactive }` after a task list (or set `interactive_tasks: "all"` / `"off"` in config) to enable client-side checkbox persistence in `localStorage` under `md2site-tasks:<site_id>:<page>` with **Copy checked as Markdown** and **Reset** controls. Checkboxes stay `disabled` without JavaScript. Note: `localStorage` scoping on `file://` varies by browser, and state is stored per-browser rather than synced to a server.

## Abbreviations (`*[ABBR]: Expansion`) & Site Glossary (`glossary`) {#abbreviations}

Define page-local abbreviations anywhere outside code fences with `*[ABBR]: Expansion`. Whole-word, case-sensitive matches are wrapped in `<abbr title="Expansion">ABBR</abbr>` in paragraphs, lists, tables, and blockquotes (never inside headings, links, code, `<dt>`, or existing `<abbr>`/`<kbd>`). Set `"glossary": "glossary.md"` in config to apply `<dt>`/`<dd>` terms site-wide on the first occurrence per page (overridden by page-local definitions; opt out per page with `glossary: false` or wrap all occurrences with `glossary_all: true`).

## Charts (`chart`) & Stats (`::: stats`) {#charts}

Use ```` ```chart type=bar|hbar|line|sparkline ... ```` with CSV or JSON array data to render deterministic, accessible inline SVG charts with a `<details class="chart-data">` table fallback and zero runtime JS (see [Charts & Stats](charts.md)). Use `::: stats` with bullet items (`**value** label` + delta line `{ .good | .bad | .neutral }`) for metric card rows.

## Inline SVG Figures (`{ .inline }`) {#svg-figure}

Attach `{ .inline }` to a local `.svg` image (`![Alt text](figs/diagram.svg "Caption"){ .inline }`) to inline the SVG inside `<figure class="svg-figure">` with an optional `<figcaption>` and a progressive **Copy SVG** button. Inline SVGs are always sanitized through [the SVG allowlist](security.md#safe-inline-svg-svgsafepy) (even under `html_policy: allow`, unless `inline_svg.trust: true`) and fall back to `<img>` with `MD2S002`/`MD2S021` if missing or over `inline_svg.max_kb` (default `256` KB).

## Cards (`::: cards`) & Galleries (`::: gallery`) {#cards}

Use `::: cards [cols=N]` with a bullet list (`- [Title](target.md) Description`) to render a responsive `<div class="cards">` grid (items without a leading link render as `<div class="card">`). Use `::: gallery from=DIR [group=tag|folder|status|none]` to generate a grouped card grid over pages and HTML artifacts (see [Galleries](galleries.md)).

## Code Annotations (`[!code ...]` & `(N)` Notes) {#code-annotations}

Attach per-line visual markers inside trailing code comments (detected via Pygments comment tokens so strings and template literals stay untouched). Supported kinds: `highlight`, `++` (added), `--` (removed), `warning`, `error`, and `focus` (optional `:N` range, e.g. `++:3`). Escape literal markers with `[\!code ++]` (printed as `[!code ++]`).

```ts
const keep = true; // [\!code highlight]
const added = 1; // [\!code ++]
const removed = 2; // [\!code --]
```

Live example (copying omits removed lines, markers, and line numbers; `llms.txt` and **Copy as Markdown** keep the original source):

```ts
const base = 1; // [!code highlight]
const added = 2; // [!code ++]
const old = 3; // [!code --]
const warn = 4; // [!code warning]
```

To attach **numbered notes**, put `(1)`–`(99)` in a trailing comment and place an ordered list immediately after the code block:

```js
const retries = 3; // (1)
```

1. Maximum retry attempts before failing.
