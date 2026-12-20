---
title: Components Reference
order: 5
---

# Components Reference

Generated from [`components.py`](../src/md2site/components.py) — the single source of truth for all v0.5 components and artifact features.

Run `md2site components` for a terminal summary or `md2site components <NAME> --json` for machine-readable details.

## Summary Table

| Component | Status | Tier | Kind | JS | Since |
|---|---|---|---|---|---|
| [`badges`](#badges) | `shipped` | `must` | `inline` | no | 0.5.0 |
| [`tldr`](#tldr) | `shipped` | `must` | `container` | no | 0.5.0 |
| [`page_header`](#page-header) | `shipped` | `must` | `frontmatter` | no | 0.5.0 |
| [`source_chips`](#source-chips) | `shipped` | `must` | `frontmatter` | no | 0.5.0 |
| [`prompt_panel`](#prompt-panel) | `shipped` | `must` | `frontmatter` | yes | 0.5.0 |
| [`copy_markdown`](#copy-markdown) | `shipped` | `must` | `meta` | yes | 0.5.0 |
| [`steps`](#steps) | `shipped` | `must` | `container` | no | 0.5.0 |
| [`compare`](#compare) | `shipped` | `must` | `container` | no | 0.5.0 |
| [`timeline`](#timeline) | `shipped` | `must` | `container` | no | 0.5.0 |
| [`cards`](#cards) | `shipped` | `must` | `container` | no | 0.5.0 |
| [`sortable_tables`](#sortable-tables) | `shipped` | `must` | `table` | yes | 0.5.0 |
| [`interactive_checklists`](#interactive-checklists) | `shipped` | `must` | `list` | yes | 0.5.0 |
| [`abbr`](#abbr) | `shipped` | `must` | `inline` | yes | 0.5.0 |
| [`glossary`](#glossary) | `shipped` | `must` | `meta` | yes | 0.5.0 |
| [`charts`](#charts) | `shipped` | `must` | `fence` | no | 0.5.0 |
| [`stats`](#stats) | `shipped` | `must` | `container` | no | 0.5.0 |
| [`safe_svg`](#safe-svg) | `shipped` | `must` | `inline` | no | 0.5.0 |
| [`svg_figure`](#svg-figure) | `shipped` | `must` | `inline` | yes | 0.5.0 |
| [`artifact_pages`](#artifact-pages) | `shipped` | `must` | `artifact` | no | 0.5.0 |
| [`artifact_search`](#artifact-search) | `shipped` | `must` | `artifact` | no | 0.5.0 |
| [`artifact_links`](#artifact-links) | `shipped` | `must` | `artifact` | no | 0.5.0 |
| [`artifact_embed`](#artifact-embed) | `shipped` | `must` | `artifact` | no | 0.5.0 |
| [`gallery`](#gallery) | `shipped` | `must` | `container` | no | 0.5.0 |
| [`components`](#components) | `shipped` | `must` | `umbrella` | no | 0.5.0 |
| [`code_markers`](#code-markers) | `shipped` | `must` | `fence` | no | 0.6.0 |
| [`code_notes`](#code-notes) | `shipped` | `must` | `fence` | yes | 0.6.0 |
| [`mermaid_links`](#mermaid-links) | `shipped` | `must` | `fence` | yes | 0.6.0 |
| [`mermaid_notes`](#mermaid-notes) | `shipped` | `must` | `fence` | yes | 0.6.0 |
| [`design_system`](#design-system) | `shipped` | `must` | `container` | no | 0.6.0 |
| [`widgets`](#widgets) | `experimental` | `must` | `fence` | yes | 0.6.0 |

## Details

### badges {#badges}

**Status:** `shipped` · **Tier:** `must` · **Kind:** `inline` · **Needs JS:** `false` · **Since:** `0.5.0`

- **Syntax:** `[Text]{.badge .variant}`
- **Rendered contract:** `<span class="badge badge-VARIANT">Text</span> (variants: neutral, info, success, warning, danger, accent)`
- **Config keys:** `attr_allowlist`
- **Accessibility:** Never rely on colour alone; include descriptive badge text. Visible borderin forced-colors and print.
- **Search text:** included

Example:

````markdown
[Blocking]{.badge .danger} [Ready]{.badge .success} [Note]{.badge}
````

### tldr {#tldr}

**Status:** `shipped` · **Tier:** `must` · **Kind:** `container` · **Needs JS:** `false` · **Since:** `0.5.0`

- **Syntax:** `::: tldr [Title]\n...\n::: or front-matter tldr: ...`
- **Rendered contract:** `<aside class="tldr" aria-label="TITLE"><pclass="tldr-title">TITLE</p>...</aside>`
- **Config keys:** none
- **Accessibility:** Uses <aside> landmark with aria-label matching the TL;DR title.
- **Search text:** included

Example:

````markdown
::: tldr
Key takeaway in one paragraph.
:::
````

### page_header {#page-header}

**Status:** `shipped` · **Tier:** `must` · **Kind:** `frontmatter` · **Needs JS:** `false` · **Since:** `0.5.0`

- **Syntax:** `front-matter: status, owner, date, updated, branch, commit, pr,generated_by, generated_at, stale_after`
- **Rendered contract:** `<div class="page-meta-box"><dl class="page-meta">...</dl></div>`
- **Config keys:** `build_date`, `remote_repo_url`
- **Accessibility:** Uses semantic <dl>/<dt>/<dd> definition list and <time datetime>.
- **Search text:** status, owner, and tags indexed in meta shard

Example:

````markdown
---
title: Service Overview
status: active
owner: '@platform'
---

# Service Overview

Body text.
````

### source_chips {#source-chips}

**Status:** `shipped` · **Tier:** `must` · **Kind:** `frontmatter` · **Needs JS:** `false` · **Since:** `0.5.0`

- **Syntax:** `front-matter: sources: [path:line-line]`
- **Rendered contract:** `<ul class="file-chips"><li><a class="file-chip"href="...">path:line</a></li></ul>`
- **Config keys:** `source_link_mode`, `remote_repo_url`
- **Accessibility:** Unordered list of links; missing files render unlinked with data-missing="true".
- **Search text:** excluded

Example:

````markdown
---
title: Sources Demo
sources: []
---

# Sources Demo

Add `sources: [src/app.py:10-25]` in front matter.
````

### prompt_panel {#prompt-panel}

**Status:** `shipped` · **Tier:** `must` · **Kind:** `frontmatter` · **Needs JS:** `true` · **Since:** `0.5.0`

- **Syntax:** `front-matter: prompt: | ... (optional prompt_open: true)`
- **Rendered contract:** `<details class="prompt-panel"><summary>The prompt</summary><preclass="prompt-text">...</pre><button class="copy-prompt" type="button"hidden>Copy prompt</button></details>`
- **Config keys:** `prompt_max_bytes`, `copy_prompt_in_markdown`
- **Accessibility:** Native <details>/<summary>; copy button hidden without JS and announcesvia aria-live.
- **Search text:** excluded

Example:

````markdown
---
title: Prompt Demo
prompt: |
  Explain the build pipeline.
---

# Prompt Demo

Body text.
````

### copy_markdown {#copy-markdown}

**Status:** `shipped` · **Tier:** `must` · **Kind:** `meta` · **Needs JS:** `true` · **Since:** `0.5.0`

- **Syntax:** `config: copy_markdown: true`
- **Rendered contract:** `<button class="copy-markdown" type="button" hidden>Copy as Markdown</button>`
- **Config keys:** `copy_markdown`, `copy_markdown_max_pages`, `copy_prompt_in_markdown`
- **Accessibility:** Hidden without JS; keyboard-activatable button with aria-live copy confirmation.
- **Search text:** excluded

Example:

````markdown
# Page Title

Body text.
````

### steps {#steps}

**Status:** `shipped` · **Tier:** `must` · **Kind:** `container` · **Needs JS:** `false` · **Since:** `0.5.0`

- **Syntax:** `::: steps [open]\n1. **Step title** `path:line`\n   Body...\n:::`
- **Rendered contract:** `<ol class="steps"><li class="step"><detailsclass="step-details"><summary><span class="step-num">1</span> <spanclass="step-title">TITLE</span></summary>...</details></li></ol>`
- **Config keys:** `source_link_mode`
- **Accessibility:** Ordered list of native <details>/<summary> disclosures; open in print.
- **Search text:** included

Example:

````markdown
::: steps open
1. **Prepare inputs**
   Validate configuration.
2. **Run build**
   Emit static HTML.
:::
````

### compare {#compare}

**Status:** `shipped` · **Tier:** `must` · **Kind:** `container` · **Needs JS:** `false` · **Since:** `0.5.0`

- **Syntax:** `::: compare [Title]\n### Option A {.recommended}\n...\n:::`
- **Rendered contract:** `<div class="compare" data-columns="N"><sectionclass="compare-option">...</section></div>`
- **Config keys:** none
- **Accessibility:** Each option is a <section>; recommended option uses text/attribute, notcolour alone.
- **Search text:** included

Example:

````markdown
::: compare Options
### Option A {.recommended}
- Fast and simple.

### Option B
- More configurable.
:::
````

### timeline {#timeline}

**Status:** `shipped` · **Tier:** `must` · **Kind:** `container` · **Needs JS:** `false` · **Since:** `0.5.0`

- **Syntax:** `::: timeline [Title]\n- **2026-12-01** Event {.success}\n:::`
- **Rendered contract:** `<div class="timeline-wrap"><ol class="timeline"><liclass="timeline-item"><span class="timeline-when">...</span><divclass="timeline-body">...</div></li></ol></div>`
- **Config keys:** none
- **Accessibility:** Ordered list <ol>; ISO dates render as <time datetime>.
- **Search text:** included

Example:

````markdown
::: timeline Release History
- **2026-12-01** Initial draft {.info}
- **2026-12-10** Production rollout {.success}
:::
````

### cards {#cards}

**Status:** `shipped` · **Tier:** `must` · **Kind:** `container` · **Needs JS:** `false` · **Since:** `0.5.0`

- **Syntax:** `::: cards [cols=3]\n- [Title](target.md) — Description\n:::`
- **Rendered contract:** `<div class="cards" data-columns="N"><a class="card" href="..."><spanclass="card-title">...</span><span class="card-desc">...</span></a></div>`
- **Config keys:** none
- **Accessibility:** Standard <a> links in a responsive CSS grid; clear focus ring.
- **Search text:** included

Example:

````markdown
::: cards cols=2

- **Card One**
  Summary text.

- **Card Two**
  More details.

:::
````

### sortable_tables {#sortable-tables}

**Status:** `shipped` · **Tier:** `must` · **Kind:** `table` · **Needs JS:** `true` · **Since:** `0.5.0`

- **Syntax:** `Markdown table followed by {.sortable} or {.sortable .filterable}`
- **Rendered contract:** `<table class="sortable" data-sortable="true"><thead><tr><thscope="col">...</th></tr></thead>...</table>`
- **Config keys:** `tables.sortable_max_rows`
- **Accessibility:** <th scope="col"> on headers; readable static table without JS; keyboardsort + aria-sort.
- **Search text:** included

Example:

````markdown
| Name | Value |
|---|---|
| Alpha | 10 |
| Beta | 2 |
{.sortable}
````

### interactive_checklists {#interactive-checklists}

**Status:** `shipped` · **Tier:** `must` · **Kind:** `list` · **Needs JS:** `true` · **Since:** `0.5.0`

- **Syntax:** `- [ ] Task item\n\n{.interactive}`
- **Rendered contract:** `<ul class="contains-task-list interactive"data-interactive-tasks="true">...<input type="checkbox" disableddata-task-id="...">...</ul>`
- **Config keys:** `interactive_tasks`, `site_id`
- **Accessibility:** Checkboxes stay disabled without JS; enabled with JS and persisted persite_id + page.
- **Search text:** included

Example:

````markdown
- [ ] First item
- [x] Done item

{.interactive}
````

### abbr {#abbr}

**Status:** `shipped` · **Tier:** `must` · **Kind:** `inline` · **Needs JS:** `true` · **Since:** `0.5.0`

- **Syntax:** `*[ABBR]: Expansion`
- **Rendered contract:** `<abbr title="Expansion">ABBR</abbr>`
- **Config keys:** none
- **Accessibility:** Uses native <abbr title>; JS adds tabindex="0" and accessible popover forkeyboard/touch.
- **Search text:** included (term text)

Example:

````markdown
*[SSG]: Static Site Generator

An SSG compiles Markdown to HTML.
````

### glossary {#glossary}

**Status:** `shipped` · **Tier:** `must` · **Kind:** `meta` · **Needs JS:** `true` · **Since:** `0.5.0`

- **Syntax:** `config: glossary: glossary.md (definition list on that page)`
- **Rendered contract:** `<abbr title="Definition">Term</abbr> (first occurrence per page)`
- **Config keys:** `glossary`
- **Accessibility:** Applies site-wide terms to first occurrence per page; page-localdefinitions take precedence.
- **Search text:** included

Example:

````markdown
Term
:   Definition of the term.
````

### charts {#charts}

**Status:** `shipped` · **Tier:** `must` · **Kind:** `fence` · **Needs JS:** `false` · **Since:** `0.5.0`

- **Syntax:** ````chart type=bar title=...\nlabel,value\nA,10\n````
- **Rendered contract:** `<figure class="chart chart-bar" data-chart-type="bar"><svg role="img"aria-labelledby="...">...</svg><details class="chart-data"><summary>Datatable</summary><table>...</table></details></figure>`
- **Config keys:** `charts.max_points`, `charts.max_per_page`
- **Accessibility:** Inline SVG with <title>/<desc> and accessible <details> data table fallback.
- **Search text:** title, caption, and table text included

Example:

````markdown
```chart type=bar title="Latency (ms)" x=week y=p95
week,p95
W1,210
W2,184
```
````

### stats {#stats}

**Status:** `shipped` · **Tier:** `must` · **Kind:** `container` · **Needs JS:** `false` · **Since:** `0.5.0`

- **Syntax:** `::: stats\n- **99.9%** Uptime\n  +0.1% vs last week {.good}\n:::`
- **Rendered contract:** `<div class="stats"><div class="stat" data-trend="good"><divclass="stat-value">...</div><div class="stat-label">...</div><divclass="stat-delta">...</div></div></div>`
- **Config keys:** none
- **Accessibility:** Readable key/value cards; trend indicated by text and data-trend, not colour alone.
- **Search text:** included

Example:

````markdown
::: stats
- **184 ms** API p95 latency
  ↓ 12% wk/wk { .good }
:::
````

### safe_svg {#safe-svg}

**Status:** `shipped` · **Tier:** `must` · **Kind:** `inline` · **Needs JS:** `false` · **Since:** `0.5.0`

- **Syntax:** `Inline <svg> under html_policy: sanitize`
- **Rendered contract:** `<svg viewBox="...">...</svg> (allowlisted elements/attrs; decorative getsaria-hidden="true")`
- **Config keys:** `html_policy`
- **Accessibility:** Decorative SVGs without title/label receive aria-hidden="true".
- **Search text:** excluded

Example:

````markdown
<svg viewBox="0 0 120 40" width="120" height="40">
<title>Safe box</title>
<rect x="2" y="2" width="116" height="36" rx="6" fill="var(--accent)"/>
</svg>
````

### svg_figure {#svg-figure}

**Status:** `shipped` · **Tier:** `must` · **Kind:** `inline` · **Needs JS:** `true` · **Since:** `0.5.0`

- **Syntax:** `![Caption](diagram.svg){.inline}`
- **Rendered contract:** `<figureclass="svg-figure"><svg>...</svg><figcaption>Caption</figcaption><buttonclass="copy-svg" type="button" hidden>Copy SVG</button></figure>`
- **Config keys:** `inline_svg.enabled`, `inline_svg.max_kb`, `inline_svg.trust`
- **Accessibility:** Wrapped in <figure>/<figcaption>; copy button hidden without JS.
- **Search text:** caption included

Example:

````markdown
![Pipeline architecture](figs/pipeline.svg){ .inline }
````

### artifact_pages {#artifact-pages}

**Status:** `shipped` · **Tier:** `must` · **Kind:** `artifact` · **Needs JS:** `false` · **Since:** `0.5.0`

- **Syntax:** `artifacts.paths globs or <meta name="md2site:artifact" content="true">`
- **Rendered contract:** `HTML artifact discovered as a first-class Site page with nav, metadata,and raw copy.`
- **Config keys:** `artifacts.enabled`, `artifacts.paths`, `artifacts.max_bytes`
- **Accessibility:** Artifact metadata (title, description) populates page title and navigation.
- **Search text:** included via artifact_search

Example:

````markdown
# Artifact Pages

HTML files with md2site:artifact meta are discovered automatically.
````

### artifact_search {#artifact-search}

**Status:** `shipped` · **Tier:** `must` · **Kind:** `artifact` · **Needs JS:** `false` · **Since:** `0.5.0`

- **Syntax:** `Automatic for discovered HTML artifact pages`
- **Rendered contract:** `Artifact title, headings, and text indexed in assets/search-index*.js.`
- **Config keys:** `artifacts.enabled`
- **Accessibility:** Artifacts appear in search results alongside Markdown pages.
- **Search text:** included

Example:

````markdown
# Artifact Search

Artifact headings and visible text are indexed.
````

### artifact_links {#artifact-links}

**Status:** `shipped` · **Tier:** `must` · **Kind:** `artifact` · **Needs JS:** `false` · **Since:** `0.5.0`

- **Syntax:** `Links and assets inside discovered HTML artifact pages`
- **Rendered contract:** `Internal links, anchors, local assets, and remote resources checked(MD2S001/002/005/023).`
- **Config keys:** `artifacts.enabled`
- **Accessibility:** Broken links inside artifacts are surfaced in build diagnostics.
- **Search text:** excluded

Example:

````markdown
# Artifact Links

Links and local assets inside HTML artifacts are checked.
````

### artifact_embed {#artifact-embed}

**Status:** `shipped` · **Tier:** `must` · **Kind:** `artifact` · **Needs JS:** `false` · **Since:** `0.5.0`

- **Syntax:** `artifacts.mode: embed (default) or standalone`
- **Rendered contract:** `<iframe class="artifact-frame" sandbox="allow-scripts ..."src="name.raw.html" title="TITLE"></iframe><a class="artifact-open"href="name.raw.html" target="_blank" rel="noopener">Open standalone</a>`
- **Config keys:** `artifacts.mode`, `artifacts.sandbox`, `artifacts.height`, `artifacts.trust`
- **Accessibility:** Iframe has descriptive title attribute; standalone link provides direct fallback.
- **Search text:** included via artifact_search

Example:

````markdown
# Artifact Embed

Embedded artifacts render in a sandboxed iframe.
````

### gallery {#gallery}

**Status:** `shipped` · **Tier:** `must` · **Kind:** `container` · **Needs JS:** `false` · **Since:** `0.5.0`

- **Syntax:** `::: gallery from=DIR [group=tag|folder|status|none][sort=title|date|order|path] [limit=N] [cols=N]`
- **Rendered contract:** `<div class="gallery" data-group-by="tag"><nav class="gallery-nav"aria-label="Groups">...</nav><section class="gallery-group"><h2>GROUP<span class="gallery-count">N</span></h2><divclass="cards">...</div></section></div>`
- **Config keys:** `gallery.default_group`
- **Accessibility:** Group jump nav has aria-label="Groups"; each group is a <section> with heading.
- **Search text:** included

Example:

````markdown
::: gallery from=. group=tag
:::
````

### components {#components}

**Status:** `shipped` · **Tier:** `must` · **Kind:** `umbrella` · **Needs JS:** `false` · **Since:** `0.5.0`

- **Syntax:** `Umbrella feature covering all v0.5 structural and inline components`
- **Rendered contract:** `All component catalog entries build and pass manifest checks.`
- **Config keys:** none
- **Accessibility:** Every component satisfies WCAG 2.1 AA contrast, keyboard, and forced-colors rules.
- **Search text:** per component

Example:

````markdown
# Components

[Ready]{.badge .success}
````

### code_markers {#code-markers}

**Status:** `shipped` · **Tier:** `must` · **Kind:** `fence` · **Needs JS:** `false` · **Since:** `0.6.0`

- **Syntax:** `Trailing comment [!code highlight|++|--|warning|error|focus[:N]]`
- **Rendered contract:** `<div class="code-block" data-notation="true"><span class="code-line" data-kind="add">...</span></div>`
- **Config keys:** `code_notation.markers`, `max_highlight_bytes`
- **Accessibility:** Gutter symbols with alt text and forced-colors/print support; never colour-only.
- **Search text:** markers stripped; code excluded

Example:

````markdown
```ts
const a = 1; // [!code ++]
const b = 2; // [!code --]
```
````

### code_notes {#code-notes}

**Status:** `shipped` · **Tier:** `must` · **Kind:** `fence` · **Needs JS:** `true` · **Since:** `0.6.0`

- **Syntax:** `Trailing comment (N) (1-99) immediately followed by an ordered list`
- **Rendered contract:** `<div class="code-annotated"><div class="code-block" data-notation="true">...<span class="code-note-ref" data-note="1">1</span>...</div><ol class="code-notes"><li id="...-note-1">...</li></ol></div>`
- **Config keys:** `code_notation.notes`
- **Accessibility:** Ordered list remains visible without JS/in print; popovers manage focus and Esc.
- **Search text:** note list text included

Example:

````markdown
```js
const retries = 3; // (1)
```

1. Maximum retry attempts.
````

### mermaid_links {#mermaid-links}

**Status:** `shipped` · **Tier:** `must` · **Kind:** `fence` · **Needs JS:** `true` · **Since:** `0.6.0`

- **Syntax:** `click NODE_ID "target.md#anchor" ["tooltip"] [_self|_blank]`
- **Rendered contract:** `<pre class="mermaid" data-links="{...}" data-src="...">...</pre>`
- **Config keys:** `mermaid`, `mermaid_interactive`
- **Accessibility:** Rendered nodes get role="link", tabindex="0", <title> tooltip, and focus ring.
- **Search text:** excluded

Example:

````markdown
```mermaid
flowchart LR
  A[Start] --> B[End]
  click A "#mermaid_links"
```
````

### mermaid_notes {#mermaid-notes}

**Status:** `shipped` · **Tier:** `must` · **Kind:** `fence` · **Needs JS:** `true` · **Since:** `0.6.0`

- **Syntax:** ````mermaid notes followed immediately by a definition list`
- **Rendered contract:** `<pre class="mermaid" data-notes="mn-..." data-src="...">...</pre><dl class="diagram-notes" id="mn-...">...</dl>`
- **Config keys:** `mermaid`, `mermaid_interactive`
- **Accessibility:** Definition list stays visible without JS/in print; JS adds region panel.
- **Search text:** definition list text included

Example:

````markdown
```mermaid notes
flowchart LR
  A[Start] --> B[End]
```

A
:   Start node.
````

### design_system {#design-system}

**Status:** `shipped` · **Tier:** `must` · **Kind:** `container` · **Needs JS:** `false` · **Since:** `0.6.0`

- **Syntax:** `::: design-system [all|colors|typography|spacing|components] ... :::`
- **Rendered contract:** `<div class="design-system" data-sections="colors,typography,spacing,components">...</div>`
- **Config keys:** `design_system.contrast_policy`, `design_system.export`, `design_system.pairs`
- **Accessibility:** Text values accompany every swatch; contrast matrix uses text Pass AA / Fail.
- **Search text:** section headings and descriptions included

Example:

````markdown
::: design-system all
:::
````

### widgets {#widgets}

**Status:** `experimental` · **Tier:** `must` · **Kind:** `fence` · **Needs JS:** `true` · **Since:** `0.6.0`

- **Syntax:** ````widget title="…" height=240 state=false export=none ... ````
- **Rendered contract:** `<figure class="widget" data-widget-id="w-…"><iframe class="widget-frame" sandbox="allow-scripts" srcdoc="…"></iframe></figure>`
- **Config keys:** `widgets.enabled`, `widgets.max_per_page`, `widgets.max_source_kb`, `widgets.state_max_kb`, `widgets.export_max_kb`, `widgets.height_min`, `widgets.height_max`
- **Accessibility:** Experimental. Host-owned Copy/Download/Reset/Reload toolbar; announce() writes to aria-live region; noscript + source fallback.
- **Search text:** widget title only (source code excluded)

Example:

````markdown
```widget title="Hello widget" height=160
<p>Hello from a sandboxed widget.</p>
```
````
