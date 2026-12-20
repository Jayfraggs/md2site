"""Single source of truth for all md2site v0.5 components and generated docs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Component:
    """Authoritative metadata for a single md2site component or page feature."""

    name: str
    tier: str
    kind: str
    syntax: str
    example: str
    contract: str
    config_keys: tuple[str, ...]
    needs_js: bool
    a11y: str
    search_text: str
    since: str
    status: str = "planned"


COMPONENTS: tuple[Component, ...] = (
    Component(
        name="badges",
        tier="must",
        kind="inline",
        syntax="[Text]{.badge .variant}",
        example="[Blocking]{.badge .danger} [Ready]{.badge .success} [Note]{.badge}",
        contract=(
            '<span class="badge badge-VARIANT">Text</span> '
            "(variants: neutral, info, success, warning, danger, accent)"
        ),
        config_keys=("attr_allowlist",),
        needs_js=False,
        a11y=(
            "Never rely on colour alone; include descriptive badge text. Visible border"
            "in forced-colors and print."
        ),
        search_text="included",
        since="0.5.0",
        status="shipped",
    ),
    Component(
        name="tldr",
        tier="must",
        kind="container",
        syntax="::: tldr [Title]\\n...\\n::: or front-matter tldr: ...",
        example="::: tldr\nKey takeaway in one paragraph.\n:::",
        contract=(
            '<aside class="tldr" aria-label="TITLE"><pclass="tldr-title">TITLE</p>...</aside>'
        ),
        config_keys=(),
        needs_js=False,
        a11y="Uses <aside> landmark with aria-label matching the TL;DR title.",
        search_text="included",
        since="0.5.0",
        status="shipped",
    ),
    Component(
        name="page_header",
        tier="must",
        kind="frontmatter",
        syntax=(
            "front-matter: status, owner, date, updated, branch, commit, pr,"
            "generated_by, generated_at, stale_after"
        ),
        example=(
            "---\ntitle: Service Overview\nstatus: active\nowner: '@platform'\n---\n\n"
            "# Service Overview\n\nBody text."
        ),
        contract='<div class="page-meta-box"><dl class="page-meta">...</dl></div>',
        config_keys=("build_date", "remote_repo_url"),
        needs_js=False,
        a11y="Uses semantic <dl>/<dt>/<dd> definition list and <time datetime>.",
        search_text="status, owner, and tags indexed in meta shard",
        since="0.5.0",
        status="shipped",
    ),
    Component(
        name="source_chips",
        tier="must",
        kind="frontmatter",
        syntax="front-matter: sources: [path:line-line]",
        example=(
            "---\ntitle: Sources Demo\nsources: []\n---\n\n"
            "# Sources Demo\n\nAdd `sources: [src/app.py:10-25]` in front matter."
        ),
        contract=(
            '<ul class="file-chips"><li><a class="file-chip"href="...">path:line</a></li></ul>'
        ),
        config_keys=("source_link_mode", "remote_repo_url"),
        needs_js=False,
        a11y='Unordered list of links; missing files render unlinked with data-missing="true".',
        search_text="excluded",
        since="0.5.0",
        status="shipped",
    ),
    Component(
        name="prompt_panel",
        tier="must",
        kind="frontmatter",
        syntax="front-matter: prompt: | ... (optional prompt_open: true)",
        example=(
            "---\ntitle: Prompt Demo\nprompt: |\n  Explain the build pipeline.\n---\n\n"
            "# Prompt Demo\n\nBody text."
        ),
        contract=(
            '<details class="prompt-panel"><summary>The prompt</summary><pre'
            'class="prompt-text">...</pre><button class="copy-prompt" type="button"'
            "hidden>Copy prompt</button></details>"
        ),
        config_keys=("prompt_max_bytes", "copy_prompt_in_markdown"),
        needs_js=True,
        a11y=(
            "Native <details>/<summary>; copy button hidden without JS and announcesvia aria-live."
        ),
        search_text="excluded",
        since="0.5.0",
        status="shipped",
    ),
    Component(
        name="copy_markdown",
        tier="must",
        kind="meta",
        syntax="config: copy_markdown: true",
        example="# Page Title\n\nBody text.",
        contract='<button class="copy-markdown" type="button" hidden>Copy as Markdown</button>',
        config_keys=("copy_markdown", "copy_markdown_max_pages", "copy_prompt_in_markdown"),
        needs_js=True,
        a11y="Hidden without JS; keyboard-activatable button with aria-live copy confirmation.",
        search_text="excluded",
        since="0.5.0",
        status="shipped",
    ),
    Component(
        name="steps",
        tier="must",
        kind="container",
        syntax="::: steps [open]\\n1. **Step title** `path:line`\\n   Body...\\n:::",
        example=(
            "::: steps open\n1. **Prepare inputs**\n   Validate configuration.\n"
            "2. **Run build**\n   Emit static HTML.\n:::"
        ),
        contract=(
            '<ol class="steps"><li class="step"><details'
            'class="step-details"><summary><span class="step-num">1</span> <span'
            'class="step-title">TITLE</span></summary>...</details></li></ol>'
        ),
        config_keys=("source_link_mode",),
        needs_js=False,
        a11y="Ordered list of native <details>/<summary> disclosures; open in print.",
        search_text="included",
        since="0.5.0",
        status="shipped",
    ),
    Component(
        name="compare",
        tier="must",
        kind="container",
        syntax="::: compare [Title]\\n### Option A {.recommended}\\n...\\n:::",
        example=(
            "::: compare Options\n### Option A {.recommended}\n- Fast and simple.\n\n"
            "### Option B\n- More configurable.\n:::"
        ),
        contract=(
            '<div class="compare" data-columns="N"><section'
            'class="compare-option">...</section></div>'
        ),
        config_keys=(),
        needs_js=False,
        a11y=(
            "Each option is a <section>; recommended option uses text/attribute, notcolour alone."
        ),
        search_text="included",
        since="0.5.0",
        status="shipped",
    ),
    Component(
        name="timeline",
        tier="must",
        kind="container",
        syntax="::: timeline [Title]\\n- **2026-12-01** Event {.success}\\n:::",
        example=(
            "::: timeline Release History\n- **2026-12-01** Initial draft {.info}\n"
            "- **2026-12-10** Production rollout {.success}\n:::"
        ),
        contract=(
            '<div class="timeline-wrap"><ol class="timeline"><li'
            'class="timeline-item"><span class="timeline-when">...</span><div'
            'class="timeline-body">...</div></li></ol></div>'
        ),
        config_keys=(),
        needs_js=False,
        a11y="Ordered list <ol>; ISO dates render as <time datetime>.",
        search_text="included",
        since="0.5.0",
        status="shipped",
    ),
    Component(
        name="cards",
        tier="must",
        kind="container",
        syntax="::: cards [cols=3]\\n- [Title](target.md) — Description\\n:::",
        example=(
            "::: cards cols=2\n\n- **Card One**\n  Summary text.\n\n"
            "- **Card Two**\n  More details.\n\n:::"
        ),
        contract=(
            '<div class="cards" data-columns="N"><a class="card" href="..."><span'
            'class="card-title">...</span><span class="card-desc">...</span></a></div>'
        ),
        config_keys=(),
        needs_js=False,
        a11y="Standard <a> links in a responsive CSS grid; clear focus ring.",
        search_text="included",
        since="0.5.0",
        status="shipped",
    ),
    Component(
        name="sortable_tables",
        tier="must",
        kind="table",
        syntax="Markdown table followed by {.sortable} or {.sortable .filterable}",
        example="| Name | Value |\n|---|---|\n| Alpha | 10 |\n| Beta | 2 |\n{.sortable}",
        contract=(
            '<table class="sortable" data-sortable="true"><thead><tr><th'
            'scope="col">...</th></tr></thead>...</table>'
        ),
        config_keys=("tables.sortable_max_rows",),
        needs_js=True,
        a11y=(
            '<th scope="col"> on headers; readable static table without JS; keyboard'
            "sort + aria-sort."
        ),
        search_text="included",
        since="0.5.0",
        status="shipped",
    ),
    Component(
        name="interactive_checklists",
        tier="must",
        kind="list",
        syntax="- [ ] Task item\\n\\n{.interactive}",
        example="- [ ] First item\n- [x] Done item\n\n{.interactive}",
        contract=(
            '<ul class="contains-task-list interactive"'
            'data-interactive-tasks="true">...<input type="checkbox" disabled'
            'data-task-id="...">...</ul>'
        ),
        config_keys=("interactive_tasks", "site_id"),
        needs_js=True,
        a11y=(
            "Checkboxes stay disabled without JS; enabled with JS and persisted persite_id + page."
        ),
        search_text="included",
        since="0.5.0",
        status="shipped",
    ),
    Component(
        name="abbr",
        tier="must",
        kind="inline",
        syntax="*[ABBR]: Expansion",
        example="*[SSG]: Static Site Generator\n\nAn SSG compiles Markdown to HTML.",
        contract='<abbr title="Expansion">ABBR</abbr>',
        config_keys=(),
        needs_js=True,
        a11y=(
            'Uses native <abbr title>; JS adds tabindex="0" and accessible popover for'
            "keyboard/touch."
        ),
        search_text="included (term text)",
        since="0.5.0",
        status="shipped",
    ),
    Component(
        name="glossary",
        tier="must",
        kind="meta",
        syntax="config: glossary: glossary.md (definition list on that page)",
        example="Term\n:   Definition of the term.",
        contract='<abbr title="Definition">Term</abbr> (first occurrence per page)',
        config_keys=("glossary",),
        needs_js=True,
        a11y=(
            "Applies site-wide terms to first occurrence per page; page-local"
            "definitions take precedence."
        ),
        search_text="included",
        since="0.5.0",
        status="shipped",
    ),
    Component(
        name="charts",
        tier="must",
        kind="fence",
        syntax="```chart type=bar title=...\\nlabel,value\\nA,10\\n```",
        example=(
            '```chart type=bar title="Latency (ms)" x=week y=p95\nweek,p95\nW1,210\nW2,184\n```'
        ),
        contract=(
            '<figure class="chart chart-bar" data-chart-type="bar"><svg role="img"'
            'aria-labelledby="...">...</svg><details class="chart-data"><summary>Data'
            "table</summary><table>...</table></details></figure>"
        ),
        config_keys=("charts.max_points", "charts.max_per_page"),
        needs_js=False,
        a11y="Inline SVG with <title>/<desc> and accessible <details> data table fallback.",
        search_text="title, caption, and table text included",
        since="0.5.0",
        status="shipped",
    ),
    Component(
        name="stats",
        tier="must",
        kind="container",
        syntax="::: stats\\n- **99.9%** Uptime\\n  +0.1% vs last week {.good}\\n:::",
        example=("::: stats\n- **184 ms** API p95 latency\n  ↓ 12% wk/wk { .good }\n:::"),
        contract=(
            '<div class="stats"><div class="stat" data-trend="good"><div'
            'class="stat-value">...</div><div class="stat-label">...</div><div'
            'class="stat-delta">...</div></div></div>'
        ),
        config_keys=(),
        needs_js=False,
        a11y="Readable key/value cards; trend indicated by text and data-trend, not colour alone.",
        search_text="included",
        since="0.5.0",
        status="shipped",
    ),
    Component(
        name="safe_svg",
        tier="must",
        kind="inline",
        syntax="Inline <svg> under html_policy: sanitize",
        example=(
            '<svg viewBox="0 0 120 40" width="120" height="40">\n'
            "<title>Safe box</title>\n"
            '<rect x="2" y="2" width="116" height="36" rx="6" fill="var(--accent)"/>\n'
            "</svg>"
        ),
        contract=(
            '<svg viewBox="...">...</svg> (allowlisted elements/attrs; decorative gets'
            'aria-hidden="true")'
        ),
        config_keys=("html_policy",),
        needs_js=False,
        a11y='Decorative SVGs without title/label receive aria-hidden="true".',
        search_text="excluded",
        since="0.5.0",
        status="shipped",
    ),
    Component(
        name="svg_figure",
        tier="must",
        kind="inline",
        syntax="![Caption](diagram.svg){.inline}",
        example="![Pipeline architecture](figs/pipeline.svg){ .inline }",
        contract=(
            "<figure"
            'class="svg-figure"><svg>...</svg><figcaption>Caption</figcaption><button'
            'class="copy-svg" type="button" hidden>Copy SVG</button></figure>'
        ),
        config_keys=("inline_svg.enabled", "inline_svg.max_kb", "inline_svg.trust"),
        needs_js=True,
        a11y="Wrapped in <figure>/<figcaption>; copy button hidden without JS.",
        search_text="caption included",
        since="0.5.0",
        status="shipped",
    ),
    Component(
        name="artifact_pages",
        tier="must",
        kind="artifact",
        syntax='artifacts.paths globs or <meta name="md2site:artifact" content="true">',
        example=(
            "# Artifact Pages\n\n"
            "HTML files with md2site:artifact meta are discovered automatically."
        ),
        contract=(
            "HTML artifact discovered as a first-class Site page with nav, metadata,and raw copy."
        ),
        config_keys=("artifacts.enabled", "artifacts.paths", "artifacts.max_bytes"),
        needs_js=False,
        a11y="Artifact metadata (title, description) populates page title and navigation.",
        search_text="included via artifact_search",
        since="0.5.0",
        status="shipped",
    ),
    Component(
        name="artifact_search",
        tier="must",
        kind="artifact",
        syntax="Automatic for discovered HTML artifact pages",
        example="# Artifact Search\n\nArtifact headings and visible text are indexed.",
        contract="Artifact title, headings, and text indexed in assets/search-index*.js.",
        config_keys=("artifacts.enabled",),
        needs_js=False,
        a11y="Artifacts appear in search results alongside Markdown pages.",
        search_text="included",
        since="0.5.0",
        status="shipped",
    ),
    Component(
        name="artifact_links",
        tier="must",
        kind="artifact",
        syntax="Links and assets inside discovered HTML artifact pages",
        example="# Artifact Links\n\nLinks and local assets inside HTML artifacts are checked.",
        contract=(
            "Internal links, anchors, local assets, and remote resources checked"
            "(MD2S001/002/005/023)."
        ),
        config_keys=("artifacts.enabled",),
        needs_js=False,
        a11y="Broken links inside artifacts are surfaced in build diagnostics.",
        search_text="excluded",
        since="0.5.0",
        status="shipped",
    ),
    Component(
        name="artifact_embed",
        tier="must",
        kind="artifact",
        syntax="artifacts.mode: embed (default) or standalone",
        example="# Artifact Embed\n\nEmbedded artifacts render in a sandboxed iframe.",
        contract=(
            '<iframe class="artifact-frame" sandbox="allow-scripts ..."'
            'src="name.raw.html" title="TITLE"></iframe><a class="artifact-open"'
            'href="name.raw.html" target="_blank" rel="noopener">Open standalone</a>'
        ),
        config_keys=("artifacts.mode", "artifacts.sandbox", "artifacts.height", "artifacts.trust"),
        needs_js=False,
        a11y="Iframe has descriptive title attribute; standalone link provides direct fallback.",
        search_text="included via artifact_search",
        since="0.5.0",
        status="shipped",
    ),
    Component(
        name="gallery",
        tier="must",
        kind="container",
        syntax=(
            "::: gallery from=DIR [group=tag|folder|status|none]"
            "[sort=title|date|order|path] [limit=N] [cols=N]"
        ),
        example="::: gallery from=. group=tag\n:::",
        contract=(
            '<div class="gallery" data-group-by="tag"><nav class="gallery-nav"'
            'aria-label="Groups">...</nav><section class="gallery-group"><h2>GROUP'
            '<span class="gallery-count">N</span></h2><div'
            'class="cards">...</div></section></div>'
        ),
        config_keys=("gallery.default_group",),
        needs_js=False,
        a11y='Group jump nav has aria-label="Groups"; each group is a <section> with heading.',
        search_text="included",
        since="0.5.0",
        status="shipped",
    ),
    Component(
        name="components",
        tier="must",
        kind="umbrella",
        syntax="Umbrella feature covering all v0.5 structural and inline components",
        example="# Components\n\n[Ready]{.badge .success}",
        contract="All component catalog entries build and pass manifest checks.",
        config_keys=(),
        needs_js=False,
        a11y="Every component satisfies WCAG 2.1 AA contrast, keyboard, and forced-colors rules.",
        search_text="per component",
        since="0.5.0",
        status="shipped",
    ),
    Component(
        name="code_markers",
        tier="must",
        kind="fence",
        syntax="Trailing comment [!code highlight|++|--|warning|error|focus[:N]]",
        example="```ts\nconst a = 1; // [!code ++]\nconst b = 2; // [!code --]\n```",
        contract=(
            '<div class="code-block" data-notation="true"><span class="code-line"'
            ' data-kind="add">...</span></div>'
        ),
        config_keys=("code_notation.markers", "max_highlight_bytes"),
        needs_js=False,
        a11y="Gutter symbols with alt text and forced-colors/print support; never colour-only.",
        search_text="markers stripped; code excluded",
        since="0.6.0",
        status="shipped",
    ),
    Component(
        name="code_notes",
        tier="must",
        kind="fence",
        syntax="Trailing comment (N) (1-99) immediately followed by an ordered list",
        example="```js\nconst retries = 3; // (1)\n```\n\n1. Maximum retry attempts.",
        contract=(
            '<div class="code-annotated"><div class="code-block" data-notation="true">'
            '...<span class="code-note-ref" data-note="1">1</span>...</div>'
            '<ol class="code-notes"><li id="...-note-1">...</li></ol></div>'
        ),
        config_keys=("code_notation.notes",),
        needs_js=True,
        a11y="Ordered list remains visible without JS/in print; popovers manage focus and Esc.",
        search_text="note list text included",
        since="0.6.0",
        status="shipped",
    ),
    Component(
        name="mermaid_links",
        tier="must",
        kind="fence",
        syntax='click NODE_ID "target.md#anchor" ["tooltip"] [_self|_blank]',
        example='```mermaid\nflowchart LR\n  A[Start] --> B[End]\n  click A "#mermaid_links"\n```',
        contract='<pre class="mermaid" data-links="{...}" data-src="...">...</pre>',
        config_keys=("mermaid", "mermaid_interactive"),
        needs_js=True,
        a11y='Rendered nodes get role="link", tabindex="0", <title> tooltip, and focus ring.',
        search_text="excluded",
        since="0.6.0",
        status="shipped",
    ),
    Component(
        name="mermaid_notes",
        tier="must",
        kind="fence",
        syntax="```mermaid notes followed immediately by a definition list",
        example="```mermaid notes\nflowchart LR\n  A[Start] --> B[End]\n```\n\nA\n:   Start node.",
        contract=(
            '<pre class="mermaid" data-notes="mn-..." data-src="...">...</pre>'
            '<dl class="diagram-notes" id="mn-...">...</dl>'
        ),
        config_keys=("mermaid", "mermaid_interactive"),
        needs_js=True,
        a11y="Definition list stays visible without JS/in print; JS adds region panel.",
        search_text="definition list text included",
        since="0.6.0",
        status="shipped",
    ),
    Component(
        name="design_system",
        tier="must",
        kind="container",
        syntax="::: design-system [all|colors|typography|spacing|components] ... :::",
        example="::: design-system all\n:::",
        contract=(
            '<div class="design-system" data-sections="colors,typography,spacing,components">'
            "...</div>"
        ),
        config_keys=(
            "design_system.contrast_policy",
            "design_system.export",
            "design_system.pairs",
        ),
        needs_js=False,
        a11y="Text values accompany every swatch; contrast matrix uses text Pass AA / Fail.",
        search_text="section headings and descriptions included",
        since="0.6.0",
        status="shipped",
    ),
    Component(
        name="widgets",
        tier="must",
        kind="fence",
        syntax='```widget title="…" height=240 state=false export=none ... ```',
        example=(
            '```widget title="Hello widget" height=160\n<p>Hello from a sandboxed widget.</p>\n```'
        ),
        contract=(
            '<figure class="widget" data-widget-id="w-…">'
            '<iframe class="widget-frame" sandbox="allow-scripts" srcdoc="…"></iframe>'
            "</figure>"
        ),
        config_keys=(
            "widgets.enabled",
            "widgets.max_per_page",
            "widgets.max_source_kb",
            "widgets.state_max_kb",
            "widgets.export_max_kb",
            "widgets.height_min",
            "widgets.height_max",
        ),
        needs_js=True,
        a11y=(
            "Experimental. Host-owned Copy/Download/Reset/Reload toolbar; "
            "announce() writes to aria-live region; noscript + source fallback."
        ),
        search_text="widget title only (source code excluded)",
        since="0.6.0",
        status="experimental",
    ),
)

COMPONENTS_BY_NAME: dict[str, Component] = {c.name: c for c in COMPONENTS}
ALL_COMPONENT_NAMES: tuple[str, ...] = tuple(c.name for c in COMPONENTS)


def component_to_dict(comp: Component) -> dict[str, Any]:
    """Return a JSON-serializable dictionary for a single ``Component``."""
    return {
        "name": comp.name,
        "status": comp.status,
        "tier": comp.tier,
        "kind": comp.kind,
        "syntax": comp.syntax,
        "example": comp.example,
        "contract": comp.contract,
        "config_keys": list(comp.config_keys),
        "needs_js": comp.needs_js,
        "a11y": comp.a11y,
        "search_text": comp.search_text,
        "since": comp.since,
    }


def render_components_markdown() -> str:
    """Generate the full ``docs/components.md`` reference page from ``COMPONENTS``."""
    lines: list[str] = [
        "---",
        "title: Components Reference",
        "order: 5",
        "---",
        "",
        "# Components Reference",
        "",
        "Generated from [`components.py`](../src/md2site/components.py) "
        "— the single source of truth for all v0.5 components and artifact features.",
        "",
        "Run `md2site components` for a terminal summary or "
        "`md2site components <NAME> --json` for machine-readable details.",
        "",
        "## Summary Table",
        "",
        "| Component | Status | Tier | Kind | JS | Since |",
        "|---|---|---|---|---|---|",
    ]
    for c in COMPONENTS:
        js_flag = "yes" if c.needs_js else "no"
        anchor = c.name.replace("_", "-")
        lines.append(
            f"| [`{c.name}`](#{anchor}) | `{c.status}` | `{c.tier}` | `{c.kind}` "
            f"| {js_flag} | {c.since} |"
        )

    lines.extend(["", "## Details", ""])
    for c in COMPONENTS:
        anchor = c.name.replace("_", "-")
        cfg = ", ".join(f"`{k}`" for k in c.config_keys) if c.config_keys else "none"
        js_flag = "true" if c.needs_js else "false"
        lines.extend(
            [
                f"### {c.name} {{#{anchor}}}",
                "",
                f"**Status:** `{c.status}` · **Tier:** `{c.tier}` · "
                f"**Kind:** `{c.kind}` · **Needs JS:** `{js_flag}` · **Since:** `{c.since}`",
                "",
                f"- **Syntax:** `{c.syntax}`",
                f"- **Rendered contract:** `{c.contract}`",
                f"- **Config keys:** {cfg}",
                f"- **Accessibility:** {c.a11y}",
                f"- **Search text:** {c.search_text}",
                "",
                "Example:",
                "",
                "````markdown",
                c.example,
                "````",
                "",
            ]
        )

    return "\n".join(lines).rstrip() + "\n"
