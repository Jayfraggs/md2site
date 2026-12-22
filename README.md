<p align="center">
  <img src="docs/assets/md2site-overview.jpg" width="860"
       alt="Hand-drawn engineering-style sketch. On the left, a folder labelled docs/ and a stack of Markdown pages labelled raw docs and .md. In the middle, a pipe feeding a gear-and-crank machine labelled transform, with a small terminal prompt showing $_. On the right, a tilted browser window labelled live HTML showing a purple sidebar, an article column, a dark syntax-highlighted code block, a Mermaid flowchart, and a search bar with a magnifying glass. The word md2site is written at the bottom.">
</p>

<div align="center">

# md2site

**Turn any folder of Markdown into a fast, offline-capable HTML docs site — with build-time link checking for humans and AI coding agents.**

[![CI](https://github.com/Jayfraggs/md2site/actions/workflows/ci.yml/badge.svg)](https://github.com/Jayfraggs/md2site/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/Jayfraggs/md2site?color=7c3aed)](https://github.com/Jayfraggs/md2site/releases)
[![PyPI](https://img.shields.io/pypi/v/md2site-cli?color=blue)](https://pypi.org/project/md2site-cli/)
[![Python 3.11 | 3.12 | 3.13](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

[Live Docs](https://jayfraggs.github.io/md2site/) · [Quickstart](#quickstart) · [Why md2site](#why-md2site) · [Features](#features) · [CLI](#commands) · [For AI Agents](#for-ai-agents)

```bash
uvx --from md2site-cli md2site build docs
```

</div>

---

## See it in action

Zero configuration required. Point `md2site` at a folder of `.md` files and get a themed, searchable, `file://`-ready site with sidebar navigation, syntax highlighting, Mermaid diagrams, and light/dark mode:

<table>
  <tr>
    <td width="50%" align="center">
      <strong>Light Mode</strong><br>
      <img src="docs/assets/preview-light.png" alt="md2site generated documentation site in light mode">
    </td>
    <td width="50%" align="center">
      <strong>Dark Mode + Mermaid</strong><br>
      <img src="docs/assets/preview-dark.png" alt="md2site generated documentation site in dark mode with Mermaid diagram">
    </td>
  </tr>
</table>

<details>
<summary>Watch the 30-second walkthrough video</summary>

https://github.com/user-attachments/assets/49c98ba6-f62b-4001-bfdb-0a869fded44e

</details>

---

## Why md2site

- **Markdown stays the source of truth.** Keep ordinary `.md` files in `docs/` with any folder depth. No framework boilerplate, no Node toolchain, no proprietary MDX lock-in.
- **Works straight from disk (`file://`).** No `fetch()` of local JSON, no ES modules, no `<base>` tags, and zero runtime network requests — open `_site/index.html` directly or host it anywhere.
- **Catches broken references before readers do.** Validates relative `.md` links, clean URLs, `[[Wikilinks]]`, `#anchors`, case mismatches (`MD2S006`), assets, and repo source links — plus opt-in `check --external` for `http(s)` URLs.
- **Speaks your existing docs dialect.** Supports GitHub alerts, MkDocs `!!!` admonitions, VitePress `:::` containers, `=== "Tab"` content tabs, `{{#include}}` / `--8<--`, `SUMMARY.md` / `mkdocs.yml` / `_sidebar.md` nav imports, TeX math (KaTeX), and opt-in Obsidian vaults.
- **Built for AI coding agents.** `md2site check --json --suggest-patch` returns structured diagnostics and unified diffs, `md2site fix --write` repairs high-confidence links atomically, and every build emits `llms.txt` + clean `<page>.md` copies.

---

## How it works

<p align="center">
  <img src="docs/assets/md2site-overview.jpg" width="860"
       alt="Hand-drawn engineering-style sketch. On the left, a folder labelled docs/ and a stack of Markdown pages labelled raw docs and .md. In the middle, a pipe feeding a gear-and-crank machine labelled transform, with a small terminal prompt showing $_. On the right, a tilted browser window labelled live HTML showing a purple sidebar, an article column, a dark syntax-highlighted code block, a Mermaid flowchart, and a search bar with a magnifying glass. The word md2site is written at the bottom.">
</p>
<p align="center"><em>md2site at a glance — sketch by Jayfraggs.</em></p>

1. **`docs/` ("raw docs")** — Your Markdown files, images, and diagrams remain plain files in Git.
2. **`md2site build` ("transform")** — A two-pass deterministic pipeline (**scan → parse → index → resolve → render → emit**) with warm incremental caching and `md2site watch` live reload.
3. **`_site/` ("live HTML")** — Standalone HTML pages with auto-generated sidebar navigation, sticky outline, build-time Pygments code highlighting, vendored Mermaid/KaTeX, and instant offline search (`Ctrl/Cmd+K` or `/`).

---

## Quickstart

### Install

```bash
pipx install md2site-cli
```

With optional full PyYAML support (`frontmatter.parser: "auto"`):

```bash
pipx install "md2site-cli[yaml]"
```

> **Note:** On PyPI the package is [`md2site-cli`](https://pypi.org/project/md2site-cli/), while the CLI command and Python module are `md2site`.

### Build, check, and watch

```text
$ md2site init docs
Initialized md2site in /path/to/repo/docs
  created /path/to/repo/docs/md2site.config.json
  created /path/to/repo/docs/custom.css
  ensured /path/to/repo/docs/_site
  added docs/_site/ to /path/to/repo/.gitignore

$ md2site build docs
Built 2 pages (8 written, 0 unchanged, 0 removed) in 40 ms [0 errors, 0 warnings]

$ md2site check docs --json
{
  "version": 1,
  "summary": { "pages": 2, "errors": 0, "warnings": 0, "infos": 0, "duration_ms": 5 },
  "diagnostics": []
}
```

Open `docs/_site/index.html` directly in your browser, or start the live-reload dev server:

```bash
md2site watch docs --open
```

---

## Features

| Area | Capabilities |
|---|---|
| **Navigation & Scale** | Auto directory tree, explicit `nav` overrides, `SUMMARY.md` / `mkdocs.yml` / `_sidebar.md` import (`nav_from`), auto-windowed sidebar above 150 pages (`nav_mode`), breadcrumbs, Prev/Next, `tags/`, backlinks |
| **Links & Vaults** | Clean extensionless/`.html`/dotted links (`link_style: "auto"`), `url_prefix`, `link_map`, `link_ignore`, `[[Wikilinks]]`, opt-in Obsidian parity (`obsidian: true` transclusions, `^blockid`, nested `#tags`, foldable callouts), `check --external` |
| **Markdown & Media** | Pygments syntax highlighting (`title`, `{lines}`, copy button), GitHub alerts, `!!!` admonitions, `:::` containers, `=== "Tab"` tabs, `==mark==`, `~sub~`, `^sup^`, `:emoji:`, `{#id}` & safe `attr_lists`, `[TOC]`, `{{#include}}` / `--8<--`, bounded `.mdx`, vendored `mermaid@12.3.0` & `katex@0.19.1` |
| **Components & Templates** | Status `[badges]{.badge}`, `::: tldr`, `::: steps`, `::: compare`, `::: timeline`, `::: stats`, `::: cards`, `::: gallery`, build-time `chart` SVGs (`bar`/`hbar`/`line`/`sparkline`), `{.sortable}`/`{.filterable}` tables, `{.interactive}` checklists, `abbr`/glossary, and `md2site new` (11 built-in + `.md2site/templates/` user templates) |
| **Provenance & Artifacts** | Page header (`status`, `owner`, `date`, `branch`, `commit`, `pr`, `stale_after`), `sources` file chips, collapsible `prompt:` panel, `copy_markdown`, safe inline SVG (`svgsafe` + `{.inline}` figure), and first-class HTML artifacts (`embed` sandboxed `<iframe>` or `standalone`) |
| **Search & Reader UX** | Offline `search-index.js` (`Ctrl/Cmd+K` or `/`) with stemming, fuzzy matching, CJK bigrams, query operators (`"phrase"`, `-neg`, `tag:`, `title:`, `in:`), auto-sharding (>400 KB), WCAG AA light/dark tokens, `<dialog>` lightbox, mobile drawer, print CSS |
| **Security & Customization** | `html_policy: "sanitize"` strict allowlist (HTML + SVG), opt-in SHA-256 `csp: true`, `head_html` / `body_end_html`, `extra_css` / `extra_js`, `StrictUndefined` `templates_dir` overrides (zero runtime Python plugins) |
| **SEO & Publishing** | `site_url` canonical/OG/Twitter tags, per-page `<html lang>` + auto `dir="rtl"`, `404.html`, `sitemap.xml`, `robots.txt`, `.nojekyll`, HTML/Netlify redirects, `CNAME` / `.well-known/**` passthrough |

---

## Commands

| Command | Arguments & flags | Description |
|---|---|---|
| `init` | `[PATH] [--force] [--with-skill]` | Create `md2site.config.json`, `custom.css`, `_site/`, `.gitignore` entry, and optional `SKILL.md` + `RECIPES.md` |
| `new` | `[TYPE] [PATH] [--title T] [--prompt TEXT \| --prompt-file F] [--sources a,b] [--status S] [--owner O] [--date D] [--force] [--list] [--json]` | Scaffold a validated page or HTML artifact from a built-in or user template |
| `components` | `[NAME] [--examples] [--json]` | List v0.5 components, print runnable examples, or inspect contracts and `template_usage` |
| `build` | `[PATH] [--config FILE] [--mode relative\|editor\|remote\|auto] [--out DIR] [--strict] [--baseline FILE] [--no-cache] [--jobs N\|auto] [--json] [--quiet] [--drafts]` | Build the static HTML documentation site |
| `check` | `[PATH] [--config FILE] [--strict] [--baseline FILE] [--update-baseline] [--external [--refresh] [--allow-private]] [--json] [--suggest-patch]` | Validate local (and optional external) links without writing HTML |
| `fix` | `[PATH] [--config FILE] [--write] [--force] [--external] [--json]` | Dry-run or apply high-confidence link & permanent-redirect fixes inside `docs_dir` |
| `doctor` | `[PATH] [--config FILE] [--json]` | Inspect an existing Markdown tree and recommend `md2site.config.json` settings |
| `clean` | `[PATH] [--config FILE] [--out DIR] [--json]` | Remove manifest-tracked build outputs and warm incremental cache |
| `explain` | `[CODE] [--list] [--json]` | Print cause, example, and fix for any `MD2Sxxx` diagnostic code |
| `graph` | `[PATH] [--config FILE] [--orphans] [--dead-ends] [--top N] [--json] [--dot]` | Inspect page link graph counts, orphans, dead ends, JSON, or Graphviz DOT |
| `watch` | `[PATH] [--config FILE] [--host 127.0.0.1] [--port 8000] [--open]` | Serve `_site/` locally with SSE live reload and incremental rebuilds |
| `hook` | *(reads JSON on stdin)* | Post-edit agent hook; prints diagnostics to stderr and exits `2` on issues |

---

## For AI Agents

- Install the agent skill via `md2site init docs --with-skill` (copies [SKILL.md](src/md2site/skill/SKILL.md) and [RECIPES.md](src/md2site/skill/RECIPES.md) to `.claude/skills/md2site/`) or wire `md2site hook` as a `PostToolUse` hook — see [docs/agents.md](docs/agents.md).
- Typical repair loop: `md2site new <type> <path>` → edit Markdown → `md2site check --json --suggest-patch` → `md2site fix --write` (or `md2site explain MD2S012`) → `md2site build`.
- Every build emits `llms.txt` (`llmstxt.org`), optional `llms-full.txt`, and front-matter-stripped `<page>.md` copies.

### Writing pages agents can hand you

Pick a shape with `md2site new <type> <path> --sources ... --prompt ...` so every deliverable starts with valid components, provenance chips, and zero broken links:

| What you want | Template | Key components |
|---|---|---|
| Architecture or feature walkthrough | `explainer` | `tldr`, `page_header`, `source_chips`, `prompt_panel`, `steps` |
| Implementation or migration plan | `plan` | `tldr`, `compare`, `badges`, `interactive_checklists` |
| Pull request summary for reviewers | `pr-writeup` | `tldr`, `source_chips`, `badges`, `steps`, `interactive_checklists` |
| Code review or audit notes | `code-review` | `stats`, `badges`, `interactive_checklists` |
| Incident postmortem | `incident` | `tldr`, `timeline`, `stats`, `steps`, `interactive_checklists` |
| Weekly/milestone status report | `status` | `stats`, `charts`, `badges` |
| Architecture decision record (ADR) | `decision` | `page_header`, `compare`, `badges` |
| Side-by-side options evaluation | `comparison` | `tldr`, `compare`, `sortable_tables` |
| Operational or on-call runbook | `runbook` | `tldr`, `steps`, `interactive_checklists`, `badges` |
| Interactive self-contained HTML widget | `html-artifact` | `artifact_pages`, `artifact_embed`, `artifact_search` |
| Index landing page for a folder | `gallery` | `tldr`, `page_header`, `gallery` |

---

## Configuration & Diagnostics

`md2site` works with zero configuration. Add an optional `md2site.config.json` to customize behavior — see [docs/configuration.md](docs/configuration.md), [docs/adopting.md](docs/adopting.md), [docs/security.md](docs/security.md), and [docs/obsidian.md](docs/obsidian.md).

<details>
<summary>View key configuration options</summary>

| Key | Default | Purpose |
|---|---|---|
| `site_title` / `site_url` | `"Project Documentation"` / `""` | Header/title and deployed base URL (`canonical`, OG, `sitemap.xml`, `robots.txt`) |
| `docs_dir` / `output_dir` / `repo_root` | `"."` / `"_site"` / `"auto"` | Source root, build output folder, and ancestor `.git` root for source links |
| `exclude` | `[]` | Linear POSIX glob patterns excluded from scanning |
| `link_style` / `url_prefix` / `link_map` / `link_ignore` | `"auto"` / `""` / `{}` / `[]` | Clean link resolution, prefix stripping, prefix rewrites, and ignored globs |
| `nav_from` / `nav_mode` | `"auto"` / `"auto"` | Auto-import `mkdocs.yml`/`SUMMARY.md`/`_sidebar.md`; windowed nav above `150` pages |
| `mdx` / `includes` | `true` / `{"enabled": true, ...}` | Bounded MDX-lite (`.mdx`, `<Tabs>`) and build-time `{{#include}}` / `--8<--` expansion |
| `obsidian` / `wikilinks` | `false` / `true` | Opt-in Obsidian vault dialect and `[[Wikilinks]]` |
| `html_policy` / `csp` | `"allow"` / `false` | Raw HTML policy (`allow` / `escape` / `sanitize`) and opt-in SHA-256 CSP `<meta>` |
| `head_html` / `body_end_html` / `extra_css` / `extra_js` / `templates_dir` | `""` / `[]` / `""` | Site extension slots, custom assets, and `StrictUndefined` Jinja template overrides |
| `ignore` / `baseline` / `external_check` | `[]` / `""` / `{...}` | Diagnostic suppressions, count-aware baseline, and `check --external` settings |
| `cache` / `jobs` | `{"enabled": true, ...}` / `1` | Warm incremental cache (`output_dir/.md2site-cache/`) and optional worker pool |
| `math` / `llms` / `search` | `{"enabled": true, ...}` | Conditional KaTeX MathML, `llms.txt` emissions, and offline sharded search |

</details>

<details>
<summary>View all 31 diagnostic codes (MD2S001–MD2S031)</summary>

| Code | Meaning | Fixable | Since |
|---|---|---|---|
| `MD2S001` | broken Markdown link (target .md not found) | yes | 0.1.0 |
| `MD2S002` | broken file/asset link | yes | 0.1.0 |
| `MD2S003` | ambiguous wikilink (resolved to nearest) | no | 0.1.0 |
| `MD2S004` | unresolved wikilink | no | 0.1.0 |
| `MD2S005` | broken anchor | yes | 0.1.0 |
| `MD2S006` | case mismatch (works here, breaks on case-sensitive FS) | yes | 0.1.0 |
| `MD2S007` | target escapes repo_root | no | 0.1.0 |
| `MD2S008` | output path / slug collision | no | 0.1.0 |
| `MD2S009` | bad front matter | no | 0.1.0 |
| `MD2S010` | remote/auto mode without remote_repo_url | no | 0.1.0 |
| `MD2S011` | relative source_link_mode fell back across filesystems | no | 0.2.0 |
| `MD2S012` | ambiguous clean link (both file and directory index exist) | no | 0.3.0 |
| `MD2S013` | duplicate explicit heading id ({#id} used twice on one page) | no | 0.3.0 |
| `MD2S014` | math expression exceeds math.max_length (left as literal text) | no | 0.3.0 |
| `MD2S015` | unterminated container/admonition/tab block (auto-closed at end of document) | no | 0.3.0 |
| `MD2S016` | doc-like files with unsupported extensions were skipped | no | 0.4.0 |
| `MD2S017` | missing include target, anchor error, path escape, cap exceeded, or include cycle | no | 0.4.0 |
| `MD2S018` | external http(s) link is broken, redirected, or could not be verified | yes | 0.4.0 |
| `MD2S019` | two pages claim the same URL path or an alias shadows a real page | no | 0.4.0 |
| `MD2S020` | imported navigation entry target was not found | no | 0.4.0 |
| `MD2S021` | unsafe or disallowed attribute or HTML construct dropped by allowlist/sanitizer | no | 0.4.0 |
| `MD2S022` | suppression rule, inline tag, or baseline entry is unused, unmatched, or invalid | no | 0.4.0 |
| `MD2S023` | page or artifact references a remote resource (breaks offline promise) | no | 0.5.0 |
| `MD2S024` | invalid chart block configuration or data | no | 0.5.0 |
| `MD2S025` | component block structure or content is invalid | no | 0.5.0 |
| `MD2S026` | page exceeds its stale_after age relative to build_date | no | 0.5.0 |
| `MD2S027` | HTML file kept as plain asset or artifact skipped | no | 0.5.0 |
| `MD2S028` | Theme token pair is below its required WCAG contrast ratio | no | 0.6.0 |
| `MD2S029` | Invalid widget parameter, height, source size, or whole-document body | no | 0.6.0 |
| `MD2S030` | Widget rendered as code or unsupported API / unresolvable token noticed | no | 0.6.0 |
| `MD2S031` | Deprecated configuration key or value is still accepted | no | 0.6.0 |

</details>

---

## Performance & Stress Testing

- **Linear scaling:** 1,000 pages cold-build in **~3.0 s**, 4,000 pages in **~10.5 s**, and 8,000 pages in **~21.5 s** (~19 KB avg HTML/page); warm no-op rebuilds take **~0.15 s** (1k pages) / **~1.6 s** (8k pages).
- **Verified offline & accessible:** Tested across Chromium, Firefox, and WebKit via `file://` with offline `axe-core`, Hypothesis property fuzzing, and 6 pinned OSS documentation corpora — see [docs/stress-testing.md](docs/stress-testing.md) and [docs/AUDIT-0.4.md](docs/AUDIT-0.4.md).

---

## Development & Contributing

```bash
git clone https://github.com/Jayfraggs/md2site.git
cd md2site
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/pytest -q
.venv/bin/md2site build docs --strict
```

See [tests/README.md](tests/README.md) and [docs/architecture.md](docs/architecture.md). Issues and PRs are welcome following [Conventional Commits](https://www.conventionalcommits.org/).

---

## License & Credits

[MIT](LICENSE) © 2026 Jayfraggs · [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md)

Built on [markdown-it-py](https://github.com/executablebooks/markdown-it-py), [mdit-py-plugins](https://github.com/executablebooks/mdit-py-plugins), [Pygments](https://pygments.org/), [Jinja2](https://jinja.palletsprojects.com/), [watchdog](https://github.com/gorakhargosh/watchdog), [Mermaid](https://mermaid.js.org/), and [KaTeX](https://katex.org/).
