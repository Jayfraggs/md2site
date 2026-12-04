# Prompt 10 — README (with the overview sketch) and dogfooded docs

**Goal:** a README that sells and explains md2site in two minutes, featuring the owner's hand-drawn overview sketch with a full walkthrough, plus a real `docs/` site that md2site builds from itself.
**Depends on:** 07, 08 (09 recommended). **Read first:** `AGENTS.md`, `PRD_v1.2.md` (all), the actual CLI `--help` output.
**Time box:** ~90 min. **Facts must come from the real CLI and config, not from memory — run the commands and copy real output.**

## Tasks
1. **Image:** confirm `docs/assets/md2site-overview.jpg` exists (added in Prompt 01). If the file is larger than ~500 KB, also create an optimized copy (same name, quality ~85) without changing the visual; keep the original aspect ratio.
2. **`README.md`** at the repo root, in this order:
   1. Title, one-line tagline, badges (CI badge: `https://github.com/Jayfraggs/md2site/actions/workflows/ci.yml/badge.svg`; license; Python versions).
   2. **The overview image + walkthrough — use the block below verbatim** (only adjust wording if the image changes).
   3. **Why md2site** — 4–5 bullets from PRD §2 (authoring vs reading; no heavy generator; dead references solved; agent-friendly checker).
   4. **Features** — grouped (Navigation, Links & references, Reading experience, Search & diagrams, Agent integration). Be concrete; no hype.
   5. **Install** — until Prompt 11 publishes: `pipx install git+https://github.com/Jayfraggs/md2site.git` and `uvx --from git+https://github.com/Jayfraggs/md2site md2site build`. Add a clearly marked line `<!-- TODO(11): replace with PyPI install (md2site-cli) after release -->`. Note that the PyPI distribution is `md2site-cli` while the command is `md2site`.
   6. **Quick start** — `md2site init && md2site build`, open `_site/index.html`; `md2site watch`; `md2site check --json`. Paste real (trimmed) terminal output.
   7. **Commands** table (from real `--help`).
   8. **Configuration** — essentials table + a link to `docs/configuration.md`; show the full JSON config once, copied from `PRD_v1.2.md §7`.
   9. **How links are resolved** — the PRD §6.3 table, plus `source_link_mode` explained with one example per mode, and diagnostics codes table.
   10. **Works offline, from `file://`** — the principles in plain language (why search is a `.js` file, why no CDN, why links go to `index.html`).
   11. **For AI agents** — SKILL.md, AGENTS.md snippet, hook, `check --json` loop; link to `docs/agents.md`.
   12. **Performance** — real measured numbers from Prompt 09 (state hardware loosely).
   13. **Non-goals**, **Development** (clone, venv, `pytest`, `ruff`, how to run the docs build), **Contributing**, **License**, **Credits** (Mermaid, Pygments, markdown-it-py, Jinja2, watchdog).
3. **Docs site** in `docs/` (all pages must pass `md2site build docs --strict` with zero diagnostics):
   `index.md` (landing, includes the image), `quickstart.md`, `cli.md`, `configuration.md`, `link-resolution.md`, `theming.md`, `search-and-mermaid.md`, `agents.md` (exists from 08), `architecture.md` (pipeline diagram as a ```mermaid block + module map), `decisions.md`, `TODO.md`, `PRD.md`. Use `01_`-style prefixes or `order:` front matter so the nav reads well. Include at least one callout, one Mermaid diagram, and several source-file links (e.g. `../src/md2site/links.py`) to prove the feature works on itself.
4. **Dogfood check:** run `md2site build docs --strict` and `md2site check docs --json`; both must be clean. Open the result mentally via the crawler from Prompt 09 or by running it against `docs/_site`. Fix any dead reference in the docs (not by weakening checks).
5. **README link check:** every relative link in `README.md` must resolve to an existing path (write a tiny test that parses the README with the same Markdown engine and asserts it).

## Verbatim README block (image + walkthrough)

````markdown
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
````

## Acceptance criteria
- [ ] The README renders correctly on GitHub (relative image path works from the repo root) and the alt text is present.
- [ ] The README's image section matches the verbatim block (wording changes only if the image itself changed).
- [ ] Every command and output shown in the README was actually run; no invented flags or config keys.
- [ ] `md2site build docs --strict` and `md2site check docs --json` are clean; the built docs show the image, a Mermaid diagram, a callout, and working source-file links.
- [ ] README link-check test passes; `ruff` + tests green.

## Out of scope
Publishing to PyPI or GitHub Pages (Prompt 11), new features.

## Commit / handoff
`docs: README with overview sketch, dogfooded docs site` → push → report (paste the final `md2site check docs --json` summary).
