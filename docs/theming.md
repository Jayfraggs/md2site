---
title: Theming & Reader UI
order: 5
---

# Theming & Reader UI

All styling, templates, and client scripts live under [`render.py`](../src/md2site/render.py) and `src/md2site/static/`.

## Flicker-Free Light & Dark Mode

- [`theme-init.js`](../src/md2site/static/js/theme-init.js) is inlined synchronously in `<head>` before any stylesheet `<link>`, reading `localStorage["md2site-theme"]` (falling back to `theme.default_mode` and `prefers-color-scheme`) and setting `data-theme` on `<html>` before first paint.
- [`pygments_css`](../src/md2site/markdown.py) emits two scoped stylesheets (`[data-theme="light"] .highlight` and `[data-theme="dark"] .highlight`) into `assets/pygments.css` so syntax highlighting works with zero client-side JavaScript.
- Design tokens (`--bg-primary`, `--bg-sidebar`, `--text-primary`, `--accent`, `--font-sans`, `--font-mono`) are injected as CSS custom properties in `<style>`.
- If `custom.css` exists in `docs_dir`, it is linked last so user overrides always win.

## Navigation & Reading Aids

- Collapsible `<details>/<summary>` sidebar tree with ancestors open and `aria-current="page"` on the active page (works even with JavaScript disabled).
- Sticky "On this page" H2/H3 table of contents with `IntersectionObserver` scrollspy.
- Breadcrumbs, document-order Previous/Next links, hover-revealed heading `#` anchors, and one-click Copy buttons on every code fence.
- Mobile drawer layout below 900 px and clean `@media print` stylesheet.

## Callouts & Content Tabs

- Callout accent variables (`--callout-note`, `--callout-tip`, `--callout-important`, `--callout-warning`, `--callout-caution`) apply across GitHub alerts, `!!!`/`???` admonitions, and `:::` containers; per-alias custom rules can target `[data-callout="<type>"]` in `custom.css`.
- [`app.js`](../src/md2site/static/js/app.js) progressively enhances `.tabs` with `data-ready="true"`, `ArrowLeft`/`ArrowRight`/`Home`/`End` keyboard navigation, cross-group label synchronization, and `localStorage["md2site-tabs"]` persistence.
- Both `.tabs:not([data-ready])` (no JavaScript) and `@media print` hide `.tabs-list` and display every `.tab-panel` stacked with its `data-label` heading.

## Accessibility & Contrast Audit

- Default light and dark CSS variables in [`md2site.css`](../src/md2site/static/css/md2site.css) are verified automatically against WCAG 2.1 AA (`>= 4.5:1`) in [`test_theme_contrast.py`](../tests/test_theme_contrast.py) across `--bg-primary`, `--bg-sidebar`, and `--bg-code`.
- Light-mode callout and diagnostic accents use `#15803d` (`tip`), `#b45309` (`warning`), and `#b91c1c` (`caution` / `--broken-color`) so titles remain legible on `--bg-sidebar` callout backgrounds, and `[data-theme="dark"] .skip-link` uses dark `#0b0f19` foreground text over `--accent` (`#a78bfa`).
- Component semantic tokens (`--badge-{neutral,info,success,warning,danger,accent}-{bg,fg,border}`, `--surface-raised`, `--tldr-bg`, `--tldr-border`, and colour-blind-safe `--chart-1`…`--chart-8`) are defined for both themes and verified for `>= 4.5:1` text contrast and `>= 3:1` border/chart contrast, with `forced-colors` and `@media print` fallbacks.
