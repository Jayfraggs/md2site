# md2site — Product Requirements Document (v1.2)

**Status:** authoritative spec for the v0.1.0 build. Supersedes PRD v1.1 wherever they differ. Changes from v1.1 are tagged **[v1.2]**.
**Repo:** https://github.com/Jayfraggs/md2site · **Python:** ≥ 3.11 · **Command:** `md2site` · **PyPI distribution name:** `md2site-cli` **[v1.2]** (the name `md2site` is already taken on PyPI by an unrelated project; the import package and the command stay `md2site`).

---

## 1. Summary
md2site turns a folder of Markdown into a static, offline-capable HTML docs site. Markdown stays the single source of truth (version control, AI-agent authoring); humans get a fast, themed, navigable reading experience that works from `file://`, localhost, or any static host.

**[v1.2]** It is also a **reference checker for AI agents**: `md2site check --json` returns machine-readable diagnostics (file, line, code, suggestion) so an agent can fix dead references in the same loop that wrote them.

## 2. Problem
- **Authoring vs. reading friction:** agents write Markdown fast; dense multi-file Markdown is tiring to read raw.
- **Heavy generators:** Docusaurus/MkDocs need dependency trees, rigid layouts, and config.
- **Dead local references:** typical converters break relative `.md` cross-links, Obsidian `[[wikilinks]]`, and links to source files/assets outside `docs/` when opened locally.

## 3. Users
- **Readers** — developers reading docs locally (`file://`) or via localhost.
- **Agents** — AI coding agents that author Markdown and trigger rebuilds (via `SKILL.md`, an `AGENTS.md` snippet, or a hook).

## 4. Principles **[v1.2]** (every design decision is checked against these)
1. **Works from `file://`.** No `fetch()` of local files, no ES modules (`type="module"`), no root-absolute URLs (`/x`), no `<base>` tag, and never link to a bare directory — always link to `…/index.html`.
2. **Zero network at runtime.** No CDNs, no web fonts. Third-party JS (Mermaid) is vendored in the package.
3. **Small dependency tree.** `markdown-it-py`, `mdit-py-plugins`, `pygments`, `jinja2`, `watchdog`. CLI uses stdlib `argparse`. No PyYAML (minimal built-in front-matter parser).
4. **Deterministic output.** Same input → byte-identical output (sorted traversal, no timestamps in HTML). Required for golden tests and for skipping unchanged writes.
5. **Never silently drop a reference.** Unresolvable references produce a diagnostic with file + line and are visibly marked in HTML (`class="broken-link"`), never removed.
6. **Fast.** 100 pages cold build < 1.5 s.

## 5. CLI contract
```
md2site init   [PATH] [--force] [--with-skill]
md2site build  [PATH] [--config FILE] [--mode relative|editor|remote|auto] [--out DIR]
               [--strict] [--json] [--quiet] [--drafts]
md2site check  [PATH] [--config FILE] [--strict] [--json]     # resolve + validate, writes nothing
md2site watch  [PATH] [--config FILE] [--host 127.0.0.1] [--port 8000] [--open]
md2site hook                                                   # agent post-edit hook; JSON on stdin (see §10)
md2site --version
```
- `PATH` defaults to `.` and is the docs directory unless the config says otherwise.
- **Zero-config [v1.2]:** if no `md2site.config.json` is found in `PATH`, run with defaults. `init` is optional.
- **Exit codes:** `0` success (warnings allowed unless `--strict`); `1` diagnostics present under `--strict`, or `check` found any warning/error; `2` usage, config, or I/O error.
- **Streams:** human-readable output goes to **stderr**. With `--json`, stdout contains exactly one JSON document and nothing else.

## 6. Functional requirements

### 6.1 `init`
Writes `md2site.config.json` (with `"repo_root": "auto"`), a `custom.css` stub, creates the output dir, and idempotently appends the output dir to the `.gitignore` **at the git root**, using the path relative to that root (e.g. `docs/_site/`). Outside a git repo: skip the `.gitignore` step with a notice. `--with-skill` copies `SKILL.md` to `<git root>/.claude/skills/md2site/SKILL.md`. Never overwrite existing files without `--force`.

### 6.2 Scanning, titles, ordering, navigation
- Recursive, deterministic (sorted) scan. Default excludes: output dir, `.git`, `node_modules`, `.venv`, `__pycache__`, any dot-directory; plus config `exclude` globs.
- Output mirrors the source hierarchy: `guide/setup.md → _site/guide/setup.html`. `index.md` (else `README.md`) in a folder becomes that folder's `index.html`. If the root has neither, generate a landing page listing top-level nav.
- **Front matter** (minimal YAML subset: `key: value`, quoted strings, booleans, ints, inline `[a, b]` lists, block `- item` lists): `title`, `order`, `hidden`, `draft`, `aliases`, `tags`. Anything unparseable → diagnostic `MD2S009`, page still builds.
  - `draft: true` is excluded unless `--drafts`. `hidden: true` builds the page but omits it from nav (still searchable unless `search: false`).
- **Title precedence:** front-matter `title` → first `#` H1 → humanized filename (strip `^\d+[_\-. ]+`, `_`/`-` → space, Title Case, keep known acronyms uppercase: API CLI UI CSS HTML JSON URL AI SQL CI CD IDE). `01_getting-started.md → Getting Started`. Folders are labelled the same way (or by their index page title).
- **Sort within a folder:** `order` (front matter) → numeric filename prefix → case-insensitive name. Index page is the folder's landing link, not a child.
- **Sidebar:** collapsible tree using `<details>/<summary>` (works with JS disabled); ancestors of the current page are `open`; current page has `aria-current="page"`.
- **Relative prefixes:** each page computes `root` (`./`, `../`, `../../`) used for all assets and nav links.
- Per page: breadcrumbs, prev/next links (document order of the nav), heading anchor links, "On this page" TOC (H2/H3, scrollspy).

### 6.3 Link resolution (the core feature)
| Source syntax | Target | Output |
|---|---|---|
| `[x](./a.md#h)` | `.md` in docs | relative `.html#h`; anchor validated |
| `[x](dir/)` | dir with index/README | `dir/index.html` |
| `[[Note]]`, `[[Note#H]]`, `[[Note\|Label]]`, `[[folder/Note]]` | page | relative HTML link |
| `![[img.png]]`, `![](./img.png)` | asset in docs | copied (mirrored path), relative URL |
| `[x](../src/server.py#L42)` | file outside docs, inside repo | per `source_link_mode` |
| `![](../assets/logo.png)` | image outside docs | copied to `_site/_external/<repo-relative path>` |
| `http(s)://`, `mailto:`, `tel:` | external | untouched; add `class="external"` and `rel="noopener"` |
| `#anchor` | same page | validated against heading ids |
| `/abs/path` | root-relative | treated as relative to the docs root |

- **Wikilink resolution order:** exact path (`folder/Note`) → filename stem (case-insensitive) → page title → front-matter alias. If several candidates: nearest (longest shared directory prefix, then shallowest, then alphabetical) wins and `MD2S003` lists the others.
- **Anchors:** GitHub-compatible slugs (lowercase, punctuation stripped, spaces → `-`, duplicates suffixed `-1`, `-2`). Validate `#fragment` against the target page's heading ids (`MD2S005`).
- **`source_link_mode`:**
  - `relative` — exact relative path from the generated HTML file back to the real file on disk (works via `file://`).
  - `editor` — `{editor_scheme}://file/<abs path>[:line]` (`vscode`, `vscode-insiders`, `cursor`; Windows → `vscode://file/C:/Users/…`).
  - `remote` — `{remote_repo_url}/blob/{remote_branch}/<repo-relative path>[#L42[-L50]]`. If `remote_repo_url` is empty: fall back to `relative` and emit `MD2S010`.
  - `auto` **[v1.2]** — emits `href` = relative path plus `data-remote` = remote URL; a tiny script keeps relative on `file://`/localhost and swaps to remote on any other host. Requires `remote_repo_url` (else behaves as `relative` + `MD2S010`).
  - `--mode` overrides config per run.
- **Line references:** `#L42`, `#L42-L50`, and `:42` suffixes on source-file links map to the right form per mode.
- **Inline code paths (opt-in, `autolink_code_paths`)** **[v1.2]:** `` `src/server.py` `` and `` `server.py:42` `` auto-link only if the file exists. Never inside fenced blocks.
- **Never touch** link-looking text inside code spans (unless the opt-in above applies) or fenced code.
- **Edge cases that must be handled:** percent-encoded paths, spaces and unicode in filenames, `README.md` as index, links to directories, Windows separators, case mismatches (`MD2S006`), targets escaping `repo_root` (`MD2S007`), output-path collisions (`MD2S008`).

### 6.4 Diagnostics **[v1.2]**
Every warning is a structured object; same data drives terminal output and `--json`.
| Code | Meaning |
|---|---|
| MD2S001 | broken Markdown link (target `.md` not found) |
| MD2S002 | broken file/asset link |
| MD2S003 | ambiguous wikilink (resolved to nearest) |
| MD2S004 | unresolved wikilink |
| MD2S005 | broken anchor |
| MD2S006 | case mismatch (works here, breaks on case-sensitive FS) |
| MD2S007 | target escapes `repo_root` |
| MD2S008 | output path / slug collision |
| MD2S009 | bad front matter |
| MD2S010 | `remote`/`auto` mode without `remote_repo_url` |

JSON shape (stdout of `--json`):
```json
{"version": 1,
 "summary": {"pages": 42, "errors": 0, "warnings": 2, "duration_ms": 310},
 "diagnostics": [{"level": "warning", "code": "MD2S001", "file": "docs/a.md", "line": 12,
                  "message": "Link target not found: ../api/tool.md",
                  "target": "../api/tool.md", "suggestion": "../api/tools.md"}]}
```
`suggestion` comes from `difflib.get_close_matches` over known pages/files. Line numbers come from the enclosing block token's `map` (approximate to the block start is acceptable for inline tokens).

### 6.5 Theming and light/dark
- Config design tokens (surface/text/accent per mode, fonts, code themes). Build injects them as CSS custom properties on `:root` and `[data-theme="dark"]`.
- Blocking inline `<head>` script sets `data-theme` before first paint (localStorage key `md2site-theme`, try/catch; `system` follows `prefers-color-scheme`). Header toggle persists the choice.
- Pygments emits **two** scoped stylesheets (`[data-theme="light"] .highlight`, `[data-theme="dark"] .highlight`). Add `color-scheme` CSS.
- `custom.css` is loaded last so users can override anything.

### 6.6 Markdown features and reader utilities
GFM tables, strikethrough, task lists, footnotes, front matter, GitHub-style alerts (`> [!NOTE|TIP|IMPORTANT|WARNING|CAUTION]`), build-time Pygments highlighting (zero client JS), heading anchors, one-click **Copy** button on code blocks (Clipboard API with `execCommand` fallback), Mermaid diagrams (vendored, loaded only on pages that use them, re-rendered on theme change, source shown on failure), print stylesheet, accessibility (skip link, landmarks, keyboard nav, focus-visible, reduced motion).

### 6.7 Search
Static index emitted as **`assets/search-index.js`** (assigns `window.__MD2SITE_INDEX__`), **not JSON** — `fetch()` of local JSON fails on `file://`. Loaded lazily (script injection) the first time the modal opens. Entries: title, URL, headings, plain-text body truncated to `search.body_chars`. Vanilla JS modal on **Ctrl/Cmd+K** and header button: tokenized prefix matching, weighted title > heading > body, highlighted snippets, ↑/↓/Enter/Esc, dialog semantics and focus trap.

### 6.8 Watch
Local `ThreadingHTTPServer` on `127.0.0.1`, `watchdog` with ~150 ms debounce, **Server-Sent Events** live reload injected **only at serve time** (never in built output). Incremental: if an edit leaves a page's title/order/hidden/headings/links unchanged, re-render that page + search index only; otherwise full (cheap) rebuild. Unchanged output files are not rewritten (content-hash). Diagnostics are reprinted after every rebuild. Static handler must not serve outside the output dir.

## 7. Configuration schema (`md2site.config.json`) **[v1.2]**
Paths are relative to the config file's directory.
```json
{
  "site_title": "Project Documentation",
  "docs_dir": ".",
  "output_dir": "_site",
  "repo_root": "auto",
  "exclude": [],
  "source_link_mode": "relative",
  "remote_repo_url": "",
  "remote_branch": "main",
  "editor_scheme": "vscode",
  "autolink_code_paths": false,
  "wikilinks": true,
  "allow_html": true,
  "mermaid": true,
  "search": { "enabled": true, "body_chars": 6000 },
  "theme": {
    "default_mode": "system",
    "accent_color": "#7c3aed",
    "accent_color_dark": "#a78bfa",
    "code_theme_light": "default",
    "code_theme_dark": "github-dark",
    "light": { "bg_primary": "#ffffff", "bg_sidebar": "#f8fafc", "text_primary": "#0f172a" },
    "dark":  { "bg_primary": "#0b0f19", "bg_sidebar": "#111827", "text_primary": "#f1f5f9" },
    "font_sans": "system-ui, -apple-system, sans-serif",
    "font_mono": "'JetBrains Mono', 'Fira Code', monospace"
  }
}
```
`repo_root: "auto"` = nearest ancestor containing `.git` (else the config's directory). Unknown keys → warning; invalid values → exit 2 with a clear message.

## 8. Non-functional requirements
- 100 % static; `_site/` works via `file://` and any static host.
- Cold build of 100 pages (~2 KB each, with code blocks) < 1.5 s on a typical laptop.
- Deterministic output (Principle 4).
- Python 3.11–3.13; Linux, macOS, Windows (paths handled with `pathlib`; URLs built with `PurePosixPath`).
- Clean git hygiene: output isolated in `_site/` and git-ignored.
- Evergreen browsers (latest Chrome, Firefox, Safari).

## 9. Non-goals **[v1.2]**
Plugin system, versioned docs, i18n, hosting/deployment tooling, WYSIWYG editing, server-side search, Node toolchain, MDX, theme marketplace, built-in PDF export (use browser print).

## 10. Agent integration **[v1.2]**
- `SKILL.md` bundled in the package and in the repo: instructs agents to run `md2site check --json`, fix diagnostics, then `md2site build`; never edit `_site/`.
- `AGENTS.md`/`CLAUDE.md` snippet documented for repos that don't use skills.
- `md2site hook`: reads a post-edit hook payload on stdin (JSON with `tool_input.file_path`), and if the path is a Markdown file under a configured docs dir, rebuilds quietly; on diagnostics prints them to **stderr** and exits **2** so the agent sees them. (Verify exact hook semantics against current agent docs before documenting.)
- Prefer a hook or a running `watch` over relying on the agent remembering to rebuild.

## 11. Scope tiers for v0.1.0
- **MUST:** scan/nav/titles, markdown engine, link rewriter (all of §6.3 except `auto` and inline-code autolink), diagnostics + `check --json/--strict`, theming + toggle, TOC, copy button, search (`.js` index), Mermaid, `init`/`build`/`check`, README with image, tests for the link resolver, CI, release.
- **SHOULD:** `watch` with SSE reload (full rebuild acceptable first, incremental second), `SKILL.md` + `init --with-skill`, `hook`, prev/next + breadcrumbs, golden tests, perf test.
- **COULD:** `source_link_mode: auto`, `autolink_code_paths`, print stylesheet polish, config `nav` override, GitHub Pages deploy of the project's own docs.
Cut from the bottom if behind schedule; never cut the MUST list.

## 12. Success criteria (measurable)
1. `md2site build` (zero-config) in a fresh docs folder produces a complete themed site in < 5 s. `uvx --from md2site-cli md2site build` works with no prior install once published.
2. **Zero dead internal references:** a test crawls every `href`/`src` in `_site/` and asserts each internal target exists on disk, over a fixture tree covering every row of §6.3.
3. `md2site check --json` reports the seeded broken links in the fixtures with correct file, line, code, and suggestion.
4. Editing a Markdown file while `watch` runs updates the browser without manual steps.
5. No built page contains `type="module"`, `fetch(`, a root-absolute `href="/`/`src="/`, a `<base>` tag, or a non-vendored external URL in `<head>`.
6. Manual `file://` pass in Chromium + Firefox: nav, search, theme toggle (no flash), Mermaid, copy button.
