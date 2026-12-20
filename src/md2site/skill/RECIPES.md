# md2site Authoring Recipes

Generated from `templates_pack/index.toml` and `components.py`. Use `md2site new <type> <path>` to start from a validated shape.

## Pick a Shape

| Request / Artifact | Template | Key Components |
|---|---|---|
| Explaining architecture, code flows, or onboarding concepts with grounded source files. | `explainer` | `tldr`, `page_header`, `source_chips`, `prompt_panel`, `steps` |
| Planning a feature, refactor, or migration where options, trade-offs, and tasks matter. | `plan` | `tldr`, `page_header`, `compare`, `badges`, `interactive_checklists` |
| Documenting a pull request or large diff for reviewers with file chips and verification steps. | `pr-writeup` | `tldr`, `page_header`, `source_chips`, `badges`, `steps`, `interactive_checklists` |
| Summarizing a code review or audit with actionable findings and severity badges. | `code-review` | `page_header`, `stats`, `badges`, `interactive_checklists` |
| Writing a postmortem, outage report, or debugging timeline with remediation items. | `incident` | `tldr`, `page_header`, `timeline`, `stats`, `steps`, `interactive_checklists` |
| Reporting weekly or milestone progress, benchmark trends, or release readiness. | `status` | `page_header`, `stats`, `charts`, `badges` |
| Capturing a durable architectural or technical decision and why alternatives were rejected. | `decision` | `page_header`, `compare`, `badges` |
| Evaluating libraries, vendors, schemas, or designs across multiple criteria. | `comparison` | `tldr`, `page_header`, `compare`, `sortable_tables` |
| Writing deployment, recovery, on-call, or maintenance procedures. | `runbook` | `tldr`, `page_header`, `steps`, `interactive_checklists`, `badges` |
| Building an interactive widget, calculator, or standalone visualization embedded via md2site. | `html-artifact` | `artifact_pages`, `artifact_embed`, `artifact_search` |
| Creating a landing or index page for a folder of reports, ADRs, or HTML artifacts. | `gallery` | `tldr`, `page_header`, `gallery` |
| Documenting a site's effective theme tokens, WCAG contrast, and visual components. | `design-system` | `tldr`, `design_system` |
| Embedding a small interactive mini-app inside a documentation page without external assets. | `widget-page` | `tldr`, `widgets` |

## Component Cheat-Sheet

- **`badges`** (inline): `[Text]{.badge .variant}`
- **`tldr`** (container): `::: tldr [Title]\n...\n::: or front-matter tldr: ...`
- **`page_header`** (frontmatter): `front-matter: status, owner, date, updated, branch, commit, pr,generated_by, generated_at, stale_after`
- **`source_chips`** (frontmatter): `front-matter: sources: [path:line-line]`
- **`prompt_panel`** (frontmatter): `front-matter: prompt: | ... (optional prompt_open: true)`
- **`copy_markdown`** (meta): `config: copy_markdown: true`
- **`steps`** (container): `::: steps [open]\n1. **Step title** `path:line`\n   Body...\n:::`
- **`compare`** (container): `::: compare [Title]\n### Option A {.recommended}\n...\n:::`
- **`timeline`** (container): `::: timeline [Title]\n- **2026-12-01** Event {.success}\n:::`
- **`cards`** (container): `::: cards [cols=3]\n- [Title](target.md) — Description\n:::`
- **`sortable_tables`** (table): `Markdown table followed by {.sortable} or {.sortable .filterable}`
- **`interactive_checklists`** (list): `- [ ] Task item\n\n{.interactive}`
- **`abbr`** (inline): `*[ABBR]: Expansion`
- **`glossary`** (meta): `config: glossary: glossary.md (definition list on that page)`
- **`charts`** (fence): ````chart type=bar title=...\nlabel,value\nA,10\n````
- **`stats`** (container): `::: stats\n- **99.9%** Uptime\n  +0.1% vs last week {.good}\n:::`
- **`safe_svg`** (inline): `Inline <svg> under html_policy: sanitize`
- **`svg_figure`** (inline): `![Caption](diagram.svg){.inline}`
- **`artifact_pages`** (artifact): `artifacts.paths globs or <meta name="md2site:artifact" content="true">`
- **`artifact_search`** (artifact): `Automatic for discovered HTML artifact pages`
- **`artifact_links`** (artifact): `Links and assets inside discovered HTML artifact pages`
- **`artifact_embed`** (artifact): `artifacts.mode: embed (default) or standalone`
- **`gallery`** (container): `::: gallery from=DIR [group=tag|folder|status|none][sort=title|date|order|path] [limit=N] [cols=N]`
- **`components`** (umbrella): `Umbrella feature covering all v0.5 structural and inline components`
- **`code_markers`** (fence): `Trailing comment [!code highlight|++|--|warning|error|focus[:N]]`
- **`code_notes`** (fence): `Trailing comment (N) (1-99) immediately followed by an ordered list`
- **`mermaid_links`** (fence): `click NODE_ID "target.md#anchor" ["tooltip"] [_self|_blank]`
- **`mermaid_notes`** (fence): ````mermaid notes followed immediately by a definition list`
- **`design_system`** (container): `::: design-system [all|colors|typography|spacing|components] ... :::`
- **`widgets`** (fence): ````widget title="…" height=240 state=false export=none ... ````

## Conventions That Make Pages Good

- **Always fill `sources` and `prompt`:** Pass `--sources` (files read) and `--prompt` / `--prompt-file` to `md2site new` so readers see provenance.
- **Put a TL;DR first:** Lead explainers, plans, PRs, incidents, and runbooks with `::: tldr`.
- **Use badges for severity:** `[Blocking]{.badge .danger}`, `[Warning]{.badge .warning}`, `[Ready]{.badge .success}`, `[Nit]{.badge .neutral}`.
- **Prefer structure over prose walls:** Use `::: steps`, `::: compare`, `::: timeline`, `::: stats`, and `::: cards`.
- **Use charts only with real data:** Never invent fake metrics; replace placeholder numbers.
- **Interactive HTML artifacts:** Use `md2site new html-artifact <path>`, keep CSS/JS offline and self-contained, and preserve the clipboard export fallback.
- **Never hand-edit `_site/`:** Always edit source files, run `md2site check --json`, then `md2site build`.
