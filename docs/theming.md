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
