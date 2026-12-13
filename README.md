# md2site

Turn a folder of Markdown into a static, offline-capable HTML docs site — with build-time link checking for humans and AI coding agents.

[![CI](https://github.com/Jayfraggs/md2site/actions/workflows/ci.yml/badge.svg)](https://github.com/Jayfraggs/md2site/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
![Python 3.11 | 3.12 | 3.13](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)

## Demo

https://github.com/user-attachments/assets/49c98ba6-f62b-4001-bfdb-0a869fded44e

## How it works

<p align="center">
  <img src="docs/assets/md2site-overview.jpg" width="900"
       alt="Hand-drawn engineering-style sketch. On the left, a folder labelled docs/ and a stack of Markdown pages labelled raw docs and .md. In the middle, a pipe feeding a gear-and-crank machine labelled transform, with a small terminal prompt showing $_. On the right, a tilted browser window labelled live HTML showing a purple sidebar, an article column, a dark syntax-highlighted code block, a Mermaid flowchart, and a search bar with a magnifying glass. The word md2site is written at the bottom.">
</p>
<p align="center"><em>md2site at a glance — sketch by Jayfraggs.</em></p>

Read the sketch left to right:

1. **`docs/` → "raw docs": your Markdown stays the source of truth.** The folder and the stack of `.md` pages on the left are ordinary files with headings, lists and fenced code — the things you commit and the things AI agents write. Any folder depth, any filenames; nothing is converted into a proprietary format.
2. **"transform": a small build machine.** The pipe feeds Markdown into the gears. The terminal prompt (`$_`) is the CLI — `md2site build` — and the gears are the pipeline stages: **scan → parse → resolve links → render**. The hand crank is `md2site watch`, which re-runs the machine whenever a file changes.
3. **"live HTML": a themed reading experience, right in the browser.** The window on the right shows what comes out:
   - **Purple sidebar** — the navigation tree, generated from your folder structure with zero routing config (the purple is the default accent colour and is configurable).
   - **Article column** — one standalone HTML page per Markdown file, titled from its first `# H1`, with a sticky "On this page" outline.
   - **Dark code panel** — syntax highlighting done at build time, so no highlighting JavaScript ships to readers.
   - **Mermaid panel** — ` ```mermaid ` blocks become diagrams, loaded only on pages that use them.
   - **Search bar and magnifier** — instant offline full-text search (Ctrl/Cmd+K).
   - Everything opens straight from disk (`file://`), from `localhost` during `watch`, or from any static host.
4. **The blueprint dimension lines** (the arrows labelled `m` and `l`) are purely decorative — a nod to an engineering drawing. They don't correspond to any setting.

## Why md2site

- **Authoring vs. reading friction:** AI agents and developers write Markdown fast, while dense multi-file Markdown is tiring to read raw.
- **No heavy generator toolchain:** No Node runtime, no framework boilerplate, no rigid directory layout — zero-config builds work out of the box.
- **Dead local references solved:** Relative `.md` cross-links, Obsidian `[[wikilinks]]`, `#anchors`, doc assets, and links to repo source files outside `docs/` all resolve cleanly for `file://`, editor URIs, or remote repository URLs.
- **Agent-friendly reference checker:** `md2site check --json` returns structured diagnostics (`file`, `line`, `code`, `suggestion`) so an agent can fix broken references in the same loop that wrote them.

## Features

- **Navigation & scale:** Recursive sorted scan, front matter `order`/`hidden`/`draft`/`permalink`/`aliases`/`redirect_from`, explicit `nav` overrides, auto-imported `SUMMARY.md` / `mkdocs.yml` / `_sidebar.md` navigation (`nav_from`), auto-windowed sidebar navigation (`nav_mode`) above 150 pages (`assets/nav-tree.js` + `nav-data.js`), breadcrumbs, Prev/Next links, `tags/index.html`, and backlinks panels.
- **Links, includes & graph:** Clean extensionless/`.html`/dotted/trailing-slash links (`link_style: "auto"`), `url_prefix` & `link_map` & `link_ignore`, `[[Wikilinks]]` and Obsidian vault parity (`"obsidian": true`: transclusions `![[Note#Heading]]`, `^blockid`, nested `#tags`, `%%comments%%`, foldable callouts), build-time `{{#include}}`/`--8<--` expansion (`includes`), `#anchor` validation, case-mismatch detection (`MD2S006`), repo source-file modes (`relative`, `editor`, `remote`, `auto`), opt-in `check --external`, internal link graph (`md2site graph`), and `sitemap.xml` / `git_dates`.
- **Markdown & diagrams:** Full YAML-subset + TOML front matter (plus optional `md2site-cli[yaml]`), bounded MDX-lite (`.mdx`, Docusaurus `<Tabs>`), build-time Pygments highlighting (`title`, `{lines}`, line numbers, Copy button), GitHub alerts, MkDocs `!!!`/`???` admonitions, VitePress `:::` containers, `=== "Tab"` content tabs, `==mark==`, `~sub~`, `^sup^`, `:emoji:`, definition lists, `{#custom-id}` & safe attribute lists (`attr_lists`), `[TOC]`, vendored `mermaid@12.3.0`, and vendored `katex@0.19.1` MathML (`$...$` / `$$...$$` / ```` ```math ````).
- **Reading, search & security UX:** Flicker-free light/dark toggle, WCAG AA–audited CSS tokens, offline `assets/search-index.js` (auto-sharded above 400 KB) with stemming/fuzzy typo tolerance/CJK bigrams/query operators via `Ctrl/Cmd+K` or `/`, heading `#` URL copy, `<dialog>` lightbox, mobile drawer, print stylesheet, strict allowlist raw-HTML sanitizer (`html_policy: "sanitize"`), extension slots (`head_html`, `body_end_html`, `extra_css`, `extra_js`, `templates_dir`), and opt-in SHA-256 `csp: true`.
- **SEO & publishing:** `site_url` canonical/Open Graph/Twitter tags, per-page `<html lang>` + automatic RTL `dir="rtl"`, emoji/file favicons, `404.html`, `sitemap.xml`, `robots.txt`, `.nojekyll`, HTML/Netlify redirects, and root passthroughs (`CNAME`, `.well-known/**`).
- **Agent integration & caching:** Single-source `MD2S001`–`MD2S022` catalog (`md2site explain`), `md2site doctor`, `check --json --suggest-patch` + `ignore` globs + count-aware `--baseline`, atomic `md2site fix --write`, warm incremental build cache (`md2site clean`, `--no-cache`, `--jobs`), `llms.txt` / `llms-full.txt` / stripped `<page>.md` emissions, bundled `SKILL.md`, `md2site hook`, and `md2site watch` live reload.

## Install

Note: the PyPI distribution name is `md2site-cli` (the `md2site` name on PyPI belongs to an unrelated project), while the CLI command and Python package remain `md2site`.

```bash
pipx install md2site-cli
```

With optional full PyYAML support (`frontmatter.parser: "auto"`):

```bash
pipx install "md2site-cli[yaml]"
```

Or run without installing:

```bash
uvx --from md2site-cli md2site build
```

## Quick start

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
  "summary": {
    "pages": 2,
    "errors": 0,
    "warnings": 0,
    "infos": 0,
    "duration_ms": 5
  },
  "diagnostics": []
}
```

Open `docs/_site/index.html` directly in your browser (`file://`), or start live reload while editing:

```bash
md2site watch docs --open
```

## Commands

| Command | Arguments & flags | Description |
|---|---|---|
| `init` | `[PATH] [--force] [--with-skill]` | Create `md2site.config.json`, `custom.css`, `_site/`, `.gitignore` entry, and optional `SKILL.md` |
| `build` | `[PATH] [--config FILE] [--mode relative\|editor\|remote\|auto] [--out DIR] [--strict] [--baseline FILE] [--no-cache] [--jobs N\|auto] [--json] [--quiet] [--drafts]` | Build the static HTML documentation site |
| `check` | `[PATH] [--config FILE] [--strict] [--baseline FILE] [--update-baseline] [--external [--refresh] [--allow-private]] [--json] [--suggest-patch]` | Resolve and validate local (and optional external) links without writing HTML |
| `fix` | `[PATH] [--config FILE] [--write] [--force] [--external] [--json]` | Dry-run or apply high-confidence link & permanent-redirect fixes inside `docs_dir` |
| `doctor` | `[PATH] [--config FILE] [--json]` | Inspect an existing Markdown tree and recommend `md2site.config.json` settings |
| `clean` | `[PATH] [--config FILE] [--out DIR] [--json]` | Remove manifest-tracked build outputs and warm incremental cache |
| `explain` | `[CODE] [--list] [--json]` | Print cause, example, and fix for any `MD2Sxxx` diagnostic code |
| `graph` | `[PATH] [--config FILE] [--orphans] [--dead-ends] [--top N] [--json] [--dot]` | Inspect page link graph counts, orphans, dead ends, JSON, or Graphviz DOT |
| `watch` | `[PATH] [--config FILE] [--host 127.0.0.1] [--port 8000] [--open]` | Serve `_site/` locally with SSE live reload and incremental rebuilds |
| `hook` | *(reads JSON on stdin)* | Post-edit agent hook; prints diagnostics to stderr and exits `2` on issues |

Run `md2site --version` or `md2site <command> --help` for full details.

## Configuration

`md2site` works with zero configuration. Place an optional `md2site.config.json` inside your docs directory to customize behavior (see [docs/configuration.md](docs/configuration.md)):

| Key | Default | Purpose |
|---|---|---|
| `site_title` | `"Project Documentation"` | Site title shown in header, browser title, and landing page |
| `site_url` | `""` | Base URL enabling canonical, OG/Twitter tags, `sitemap.xml`, `robots.txt`, and full-chrome `404.html` |
| `docs_dir` | `"."` | Source Markdown root relative to the config file |
| `output_dir` | `"_site"` | Generated HTML output directory |
| `repo_root` | `"auto"` | Ancestor `.git` root (or config dir) used to resolve source links |
| `exclude` | `[]` | Linear POSIX glob patterns excluded from scanning |
| `link_style` / `url_prefix` / `link_map` / `link_ignore` | `"auto"` / `""` / `{}` / `[]` | Clean link resolution, prefix stripping, prefix rewrites, and intentional-unbuilt globs |
| `nav_from` / `nav_mode` | `"auto"` / `"auto"` | Auto-import `mkdocs.yml`/`SUMMARY.md`/`_sidebar.md`; switch to windowed nav above `150` pages |
| `mdx` / `includes` | `true` / `{"enabled": true, ...}` | Bounded MDX-lite (`.mdx`, `<Tabs>`) and build-time `{{#include}}` / `--8<--` expansion |
| `obsidian` / `wikilinks` | `false` / `true` | Opt-in Obsidian vault dialect (transclusions, `^blockid`, nested `#tags`, comments, callouts) |
| `html_policy` / `csp` | `"allow"` / `false` | Raw HTML policy (`allow` / `escape` / `sanitize`) and opt-in SHA-256 Content-Security-Policy `<meta>` |
| `head_html` / `body_end_html` / `extra_css` / `extra_js` / `templates_dir` | `""` / `[]` / `""` | Safe site extension slots, custom assets, and `StrictUndefined` Jinja template overrides |
| `ignore` / `baseline` / `external_check` | `[]` / `""` / `{...}` | Diagnostic suppressions, count-aware adoption baseline, and `check --external` config |
| `cache` / `jobs` | `{"enabled": true, ...}` / `1` | Warm incremental cache (`output_dir/.md2site-cache/`) and optional worker pool |
| `math` / `llms` | `{"enabled": true, ...}` | Conditional vendored KaTeX MathML and `llms.txt` / `llms-full.txt` / `<page>.md` emissions |
| `search` | `{"enabled": true, ...}` | Offline search modal (`Ctrl/Cmd+K` or `/`) with stemming, fuzzy matching, CJK bigrams, and auto-sharding |

See [docs/configuration.md](docs/configuration.md), [docs/adopting.md](docs/adopting.md), [docs/security.md](docs/security.md), and [docs/obsidian.md](docs/obsidian.md) for the complete default JSON schema and guides.

## How links are resolved

| Source syntax | Target | Output |
|---|---|---|
| `[x](./a.md#h)`, `[x](./a)`, `[x](a.html#h)`, `[x](/api/v1.2)` | Page in docs (`link_style: "auto"`) | Relative `.html#h`; anchor validated |
| `[x](dir/)` | Directory with `index.md` / `README.md` | `dir/index.html` |
| `[[Note]]`, `[[Note#H]]`, `[[Note\|Label]]`, `[[folder/Note]]` | Page | Relative HTML link (path → stem → title → alias) |
| `![[img.png]]`, `![](./img.png)` | Asset in docs | Copied to mirrored path, relative URL |
| `[x](../src/server.py#L42)` | File outside docs, inside `repo_root` | Rewritten per `source_link_mode` |
| `![](../assets/logo.png)` | Image outside docs | Copied to `_site/_external/<repo-relative path>` |
| `http(s)://`, `//cdn/x`, `mailto:`, `tel:`, `javascript:`, `data:` | External / ignored scheme | Untouched; `http(s)://` and `//` get `class="external"` and `rel="noopener"` |
| `#anchor` | Same page | Validated against heading IDs |
| `/abs/path` | Root-relative | Treated as relative to `docs_dir` |

### `source_link_mode`

- `relative` — exact relative path back to the file on disk (e.g. `../../src/server.py#L42`).
- `editor` — IDE URI (e.g. `vscode://file/<abs-path>:42`).
- `remote` — repository blob URL (`{remote_repo_url}/blob/{remote_branch}/src/server.py#L42`).
- `auto` — emits `href` as `relative` plus `data-remote`, swapping to remote on non-local HTTP hosts.

### Diagnostics codes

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

## Works offline, from `file://`

Browsers enforce strict restrictions when opening HTML files straight from disk:

- **No `fetch()` of local JSON:** search emits `assets/search-index.js` (`window.__MD2SITE_INDEX__=[...];`) and injects it via a classic `<script>` tag instead of fetching JSON.
- **No ES modules or `<base>` tags:** scripts use classic `<script defer>` and every link/asset uses explicit relative paths (`./`, `../`).
- **No bare directory links:** folder links always resolve to explicit `…/index.html` files.
- **Zero runtime network requests:** system font stacks by default, build-time Pygments CSS, and vendored `mermaid.min.js`.

## For AI agents

- Install the skill with `md2site init docs --with-skill` (copies [SKILL.md](src/md2site/skill/SKILL.md) to `.claude/skills/md2site/SKILL.md`) or wire `md2site hook` as a `PostToolUse` hook — see [docs/agents.md](docs/agents.md).
- Typical repair loop: edit Markdown → `md2site check --json --suggest-patch` → `md2site fix --write` (or look up codes with `md2site explain MD2S012`) → `md2site build`.
- Every build emits `llms.txt` (`llmstxt.org`), optional `llms-full.txt`, and front-matter-stripped `<page>.md` copies.

## Performance & Stress Testing

- Scaling is linear (`O(n log n)` / sub-linear per-page HTML via windowed nav): 1,000 pages cold-build in **~3.0 s**, 4,000 pages in **~10.5 s**, and 8,000 pages in **~21.5 s** with ~19 KB avg HTML per page (while warm no-op rebuilds complete in **~0.15 s** on 1,000 pages and **~1.6 s** on 8,000 pages).
- Incremental `watch` re-renders only the edited page cleanly in < 150 ms; unchanged outputs are skipped by content comparison.
- Install stress & fuzz tooling with `pip install -e ".[dev,stress]"` and run `pytest -m "stress and not browser" --stress-profile quick` or `pytest -m realworld -v` — see [docs/stress-testing.md](docs/stress-testing.md) and [docs/AUDIT-0.4.md](docs/AUDIT-0.4.md).
- Run real-browser `file://` Playwright + offline `axe-core` accessibility verification across Chromium, Firefox, and WebKit with `pip install -e ".[dev,stress,browser]"` and `pytest -m browser --browsers chromium` (see [docs/stress-testing.md](docs/stress-testing.md)).

## Non-goals

Runtime Python plugin API (uses static template/HTML/asset extension points instead), versioned docs, i18n, hosting/deployment tooling, WYSIWYG editing, server-side search, Node build toolchain, interactive JSX/React hydration (static MDX-lite `<Tabs>` and placeholders only), theme marketplace, and built-in PDF export (use browser print).

## Development

```bash
git clone https://github.com/Jayfraggs/md2site.git
cd md2site
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q --cov=md2site --cov-report=term-missing
.venv/bin/md2site build docs --strict
```

See [tests/README.md](tests/README.md) for fixture and golden snapshot instructions, and [docs/architecture.md](docs/architecture.md) for the pipeline overview.

## Contributing

Issues and pull requests are welcome. Please run `ruff check .`, `ruff format --check .`, and `pytest -q` before submitting changes, and follow [Conventional Commits](https://www.conventionalcommits.org/).

## License

[MIT](LICENSE) © 2026 Jayfraggs. See [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) for vendored Mermaid license details.

## Credits

Built on [markdown-it-py](https://github.com/executablebooks/markdown-it-py), [mdit-py-plugins](https://github.com/executablebooks/mdit-py-plugins), [Pygments](https://pygments.org/), [Jinja2](https://jinja.palletsprojects.com/), [watchdog](https://github.com/gorakhargosh/watchdog), and [Mermaid](https://mermaid.js.org/).
