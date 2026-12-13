---
title: Overview
order: 0
---

# md2site

**md2site** compiles a folder of Markdown into a static, offline-capable HTML documentation site — while validating every link, anchor, wikilink, and asset reference along the way.

![Hand-drawn overview of md2site pipeline from docs/ Markdown to live HTML](./assets/md2site-overview.jpg)

> [!TIP]
> Zero configuration is required. Run `md2site build docs` in any Markdown folder to emit a complete `_site/` that opens directly via `file://` with search, light/dark theme switching, copyable code blocks, and Mermaid diagrams.

## Where to Start

- [Quickstart](./quickstart.md) — initialize, build, check, and watch in under two minutes.
- [CLI Reference](./cli.md) — every subcommand, flag, and exit code.
- [Configuration](./configuration.md) — customize titles, excludes, themes, and link modes.
- [Checking External Links](./checking-links.md) — opt-in, cached, polite `http(s)` link checking with `check --external`.
- [Navigation & Importing](./navigation.md) — `SUMMARY.md`, `mkdocs.yml`, `_sidebar.md`, `nav_unlisted`, and section pages.
- [Link Resolution & Diagnostics](./link-resolution.md) — relative `.md` links, `[[Wikilinks]]`, repo source links, and `MD2S001`–`MD2S010`.
- [Theming & Reader UI](./theming.md) — CSS tokens, light/dark toggle, Pygments highlighting, and print styles.
- [Search & Mermaid](./search-and-mermaid.md) — offline `search-index.js` modal and vendored Mermaid diagrams.
- [Reading Features & Link Graph](./reading-features.md) — backlinks, edit links, git dates, tags, lightbox, and `md2site graph`.
- [Obsidian Vault Publishing](./obsidian.md) — `obsidian: true`, transclusions, `^blockid`, nested `#tags`, comments, and foldable callouts.
- [Security & HTML Sanitization](./security.md) — `html_policy` (`allow` / `escape` / `sanitize`) and trust boundaries.
- [AI Agent Integration](./agents.md) — `SKILL.md`, `AGENTS.md` snippet, and `md2site hook`.
- [Architecture](./architecture.md) — two-pass pipeline diagram and module map (see [`build.py`](../src/md2site/build.py)).
- [v0.3.0 Final Audit](./AUDIT-0.3.md) — traceability matrix, stress/Hypothesis/corpus benchmarks, wheel checks, and release verdict.
- [v0.4.0 Final Audit](./AUDIT-0.4.md) — v0.4 traceability, multi-engine browser/a11y/security verification, full stress/Hypothesis/realworld results, and release sign-off.
