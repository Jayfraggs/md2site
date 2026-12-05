# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-05

### Added

- Zero-config Markdown-to-HTML static site compiler (`md2site build`, `md2site watch`, `md2site check`, `md2site init`, `md2site hook`).
- Works cleanly from `file://` as well as HTTP hosts (`relative` URLs everywhere, no `fetch()`, no ES modules, no `<base>`, explicit `index.html` targets, system fonts only).
- Two-pass build pipeline (`scan -> parse -> index -> resolve -> render -> emit`) with SHA-256 hash-skipping incremental writes and deterministic output.
- Full-fidelity GFM rendering via `markdown-it-py`: tables, task lists, footnotes, GitHub alerts (`[!NOTE]`, `[!TIP]`, `[!IMPORTANT]`, `[!WARNING]`, `[!CAUTION]`), heading anchors, build-time Pygments syntax highlighting with copy buttons, and front matter (`---` / `+++`).
- Intelligent link and reference resolution: relative and root-relative `.md` links, directory `index.md`/`README.md` resolution, `[[Wikilinks]]` and `![[embeds]]` with nearest-match tie-breaking, heading `#anchor` validation, case-mismatch detection (`MD2S006`), repo source-file linking (`relative`, `editor`, `remote`, `auto`), and opt-in inline-code path autolinking.
- Structured compiler diagnostics (`MD2S001`–`MD2S011`) with machine-readable `md2site check --json` and `--strict` gate.
- Responsive reader UI with flicker-free light/dark toggle, configurable CSS tokens, reading-time metadata, collapsible mobile navigation drawer, right-hand TOC spy, prev/next links, and print stylesheet.
- Offline client-side search (`Ctrl`/`Cmd+K`) powered by `assets/search-index.js` loaded lazily on demand, with vendored offline Mermaid (`mermaid@12.3.0`) included only on pages containing diagrams.
- Agent integration: `md2site init --with-skill` (`SKILL.md`), `md2site hook` post-edit stdin validator, `md2site check --json`, and live-reloading `md2site watch` server with SSE.
- Dogfooded project documentation under `docs/` and automated CI/release/Pages workflows.

### Known Limitations

- Inline link diagnostic line numbers point to the enclosing block token's start line (approximate rather than exact inline column/line).
- `source_link_mode: "relative"` assumes the generated `_site/` directory remains inside the repository checkout.
- The client-side `assets/search-index.js` index scales linearly with total documentation text.
- No third-party plugin system (intentional non-goal).
