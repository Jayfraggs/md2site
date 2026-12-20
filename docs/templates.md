---
title: Page Templates
order: 6
---

# Page Templates

Generated from [`index.toml`](../src/md2site/templates_pack/index.toml) and [`components.py`](../src/md2site/components.py). Scaffold any shape with:

```bash
md2site new <type> <path> --title "My Title" --sources src/app.py
```

User-defined templates in `.md2site/templates/*.md` (≤ 64 KB, with `template: <desc>` front matter) are listed alongside built-ins and override matching names.

## Quick Pick Table

| Template | When to use | Components |
|---|---|---|
| [`explainer`](#explainer) | Explaining architecture, code flows, or onboarding concepts with grounded source files. | [`tldr`](./components.md#tldr), [`page_header`](./components.md#page-header), [`source_chips`](./components.md#source-chips), [`prompt_panel`](./components.md#prompt-panel), [`steps`](./components.md#steps) |
| [`plan`](#plan) | Planning a feature, refactor, or migration where options, trade-offs, and tasks matter. | [`tldr`](./components.md#tldr), [`page_header`](./components.md#page-header), [`compare`](./components.md#compare), [`badges`](./components.md#badges), [`interactive_checklists`](./components.md#interactive-checklists) |
| [`pr-writeup`](#pr-writeup) | Documenting a pull request or large diff for reviewers with file chips and verification steps. | [`tldr`](./components.md#tldr), [`page_header`](./components.md#page-header), [`source_chips`](./components.md#source-chips), [`badges`](./components.md#badges), [`steps`](./components.md#steps), [`interactive_checklists`](./components.md#interactive-checklists) |
| [`code-review`](#code-review) | Summarizing a code review or audit with actionable findings and severity badges. | [`page_header`](./components.md#page-header), [`stats`](./components.md#stats), [`badges`](./components.md#badges), [`interactive_checklists`](./components.md#interactive-checklists) |
| [`incident`](#incident) | Writing a postmortem, outage report, or debugging timeline with remediation items. | [`tldr`](./components.md#tldr), [`page_header`](./components.md#page-header), [`timeline`](./components.md#timeline), [`stats`](./components.md#stats), [`steps`](./components.md#steps), [`interactive_checklists`](./components.md#interactive-checklists) |
| [`status`](#status) | Reporting weekly or milestone progress, benchmark trends, or release readiness. | [`page_header`](./components.md#page-header), [`stats`](./components.md#stats), [`charts`](./components.md#charts), [`badges`](./components.md#badges) |
| [`decision`](#decision) | Capturing a durable architectural or technical decision and why alternatives were rejected. | [`page_header`](./components.md#page-header), [`compare`](./components.md#compare), [`badges`](./components.md#badges) |
| [`comparison`](#comparison) | Evaluating libraries, vendors, schemas, or designs across multiple criteria. | [`tldr`](./components.md#tldr), [`page_header`](./components.md#page-header), [`compare`](./components.md#compare), [`sortable_tables`](./components.md#sortable-tables) |
| [`runbook`](#runbook) | Writing deployment, recovery, on-call, or maintenance procedures. | [`tldr`](./components.md#tldr), [`page_header`](./components.md#page-header), [`steps`](./components.md#steps), [`interactive_checklists`](./components.md#interactive-checklists), [`badges`](./components.md#badges) |
| [`html-artifact`](#html-artifact) | Building an interactive widget, calculator, or standalone visualization embedded via md2site. | [`artifact_pages`](./components.md#artifact-pages), [`artifact_embed`](./components.md#artifact-embed), [`artifact_search`](./components.md#artifact-search) |
| [`gallery`](#gallery) | Creating a landing or index page for a folder of reports, ADRs, or HTML artifacts. | [`tldr`](./components.md#tldr), [`page_header`](./components.md#page-header), [`gallery`](./components.md#gallery) |
| [`design-system`](#design-system) | Documenting a site's effective theme tokens, WCAG contrast, and visual components. | [`tldr`](./components.md#tldr), [`design_system`](./components.md#design-system) |
| [`widget-page`](#widget-page) | Embedding a small interactive mini-app inside a documentation page without external assets. | [`tldr`](./components.md#tldr), [`widgets`](./components.md#widgets) |

## Template Details

### explainer {#explainer}

Walk through how a system, module, or workflow works with sources and steps.

- **When to use:** Explaining architecture, code flows, or onboarding concepts with grounded source files.
- **Components:** [`tldr`](./components.md#tldr), [`page_header`](./components.md#page-header), [`source_chips`](./components.md#source-chips), [`prompt_panel`](./components.md#prompt-panel), [`steps`](./components.md#steps)
- **Default status:** `draft`

```bash
md2site new explainer docs/explainer.md
```

### plan {#plan}

Compare options, record key decisions, flag risks with badges, and track an interactive checklist.

- **When to use:** Planning a feature, refactor, or migration where options, trade-offs, and tasks matter.
- **Components:** [`tldr`](./components.md#tldr), [`page_header`](./components.md#page-header), [`compare`](./components.md#compare), [`badges`](./components.md#badges), [`interactive_checklists`](./components.md#interactive-checklists)
- **Default status:** `proposed`

```bash
md2site new plan docs/plan.md
```

### pr-writeup {#pr-writeup}

Summarize a pull request with risk badges, a walkthrough, test plan, and changed files.

- **When to use:** Documenting a pull request or large diff for reviewers with file chips and verification steps.
- **Components:** [`tldr`](./components.md#tldr), [`page_header`](./components.md#page-header), [`source_chips`](./components.md#source-chips), [`badges`](./components.md#badges), [`steps`](./components.md#steps), [`interactive_checklists`](./components.md#interactive-checklists)
- **Default status:** `ready`

```bash
md2site new pr-writeup docs/pr-writeup.md
```

### code-review {#code-review}

Report review stats, findings with Blocking/Nit badges, per-file notes, and a merge checklist.

- **When to use:** Summarizing a code review or audit with actionable findings and severity badges.
- **Components:** [`page_header`](./components.md#page-header), [`stats`](./components.md#stats), [`badges`](./components.md#badges), [`interactive_checklists`](./components.md#interactive-checklists)
- **Default status:** `in-review`

```bash
md2site new code-review docs/code-review.md
```

### incident {#incident}

Document an incident with a timeline, impact stats, root-cause steps, and follow-up tasks.

- **When to use:** Writing a postmortem, outage report, or debugging timeline with remediation items.
- **Components:** [`tldr`](./components.md#tldr), [`page_header`](./components.md#page-header), [`timeline`](./components.md#timeline), [`stats`](./components.md#stats), [`steps`](./components.md#steps), [`interactive_checklists`](./components.md#interactive-checklists)
- **Default status:** `resolved`

```bash
md2site new incident docs/incident.md
```

### status {#status}

Share project metrics, a trend chart, highlights, risks with badges, and next steps.

- **When to use:** Reporting weekly or milestone progress, benchmark trends, or release readiness.
- **Components:** [`page_header`](./components.md#page-header), [`stats`](./components.md#stats), [`charts`](./components.md#charts), [`badges`](./components.md#badges)
- **Default status:** `on-track`

```bash
md2site new status docs/status.md
```

### decision {#decision}

Record an ADR with status header, context, option comparison, decision, and consequences.

- **When to use:** Capturing a durable architectural or technical decision and why alternatives were rejected.
- **Components:** [`page_header`](./components.md#page-header), [`compare`](./components.md#compare), [`badges`](./components.md#badges)
- **Default status:** `proposed`

```bash
md2site new decision docs/decision.md
```

### comparison {#comparison}

Evaluate alternatives side-by-side using compare cards, a sortable matrix, and a recommendation.

- **When to use:** Evaluating libraries, vendors, schemas, or designs across multiple criteria.
- **Components:** [`tldr`](./components.md#tldr), [`page_header`](./components.md#page-header), [`compare`](./components.md#compare), [`sortable_tables`](./components.md#sortable-tables)
- **Default status:** `draft`

```bash
md2site new comparison docs/comparison.md
```

### runbook {#runbook}

Provide copyable step-by-step procedures, preflight checklists, and rollback instructions.

- **When to use:** Writing deployment, recovery, on-call, or maintenance procedures.
- **Components:** [`tldr`](./components.md#tldr), [`page_header`](./components.md#page-header), [`steps`](./components.md#steps), [`interactive_checklists`](./components.md#interactive-checklists), [`badges`](./components.md#badges)
- **Default status:** `active`

```bash
md2site new runbook docs/runbook.md
```

### html-artifact {#html-artifact}

Self-contained offline HTML artifact with light/dark theme tokens, landmarks, and export fallback.

- **When to use:** Building an interactive widget, calculator, or standalone visualization embedded via md2site.
- **Components:** [`artifact_pages`](./components.md#artifact-pages), [`artifact_embed`](./components.md#artifact-embed), [`artifact_search`](./components.md#artifact-search)
- **Default status:** `ready`

```bash
md2site new html-artifact docs/html-artifact.html
```

### gallery {#gallery}

Index page that automatically groups and renders sibling pages and artifacts as cards.

- **When to use:** Creating a landing or index page for a folder of reports, ADRs, or HTML artifacts.
- **Components:** [`tldr`](./components.md#tldr), [`page_header`](./components.md#page-header), [`gallery`](./components.md#gallery)
- **Default status:** `active`

```bash
md2site new gallery docs/gallery.md
```

### design-system {#design-system}

Generated living style guide with light/dark swatches, contrast matrix, type scale, and specimens.

- **When to use:** Documenting a site's effective theme tokens, WCAG contrast, and visual components.
- **Components:** [`tldr`](./components.md#tldr), [`design_system`](./components.md#design-system)
- **Default status:** `active`

```bash
md2site new design-system docs/design-system.md
```

### widget-page {#widget-page}

Page containing an experimental sandboxed widget skeleton with slider, state, export, and a11y.

- **When to use:** Embedding a small interactive mini-app inside a documentation page without external assets.
- **Components:** [`tldr`](./components.md#tldr), [`widgets`](./components.md#widgets)
- **Default status:** `active`

```bash
md2site new widget-page docs/widget-page.md
```
