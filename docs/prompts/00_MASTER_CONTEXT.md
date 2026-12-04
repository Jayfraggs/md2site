# 00 — Master Context (read first, every session)

You are building **md2site**: a Python CLI + agent skill that compiles a folder of Markdown into a static, offline-capable HTML docs site. The authoritative spec is **`PRD_v1.2.md`** (copied to `docs/PRD.md` in Prompt 01). If a prompt and the PRD disagree, the PRD wins; record the conflict in `docs/decisions.md`.

- Repo: https://github.com/Jayfraggs/md2site.git (branch `main`). **It is not empty** (one existing commit). Inspect before changing anything; never delete or overwrite existing files without reading them first.
- Import package: `md2site` · command: `md2site` · PyPI distribution name: `md2site-cli` (the name `md2site` is taken on PyPI by an unrelated project).
- Deadline: ship v0.1.0 by end of **2026-12-05**. Speed matters, but the MUST list in PRD §11 is never cut.

## Standing rules (these become `AGENTS.md` in the repo)

1. **Read the PRD sections named in your prompt before coding.** Build only what the current prompt asks. Park anything else in `docs/TODO.md`.
2. **Principles (PRD §4) are hard constraints:** works from `file://` (no `fetch` of local files, no ES modules, no root-absolute URLs, no `<base>`, never link to a bare directory); zero runtime network (vendored JS, system fonts); deterministic output; never silently drop a reference; small dependency tree.
3. **Allowed runtime dependencies:** `markdown-it-py`, `mdit-py-plugins`, `pygments`, `jinja2`, `watchdog`. CLI is stdlib `argparse`. Anything else needs a one-line justification in `docs/decisions.md` first. Dev extras: `pytest`, `ruff`, `build`.
4. **Code style:** Python ≥ 3.11, `from __future__ import annotations`, full type hints, `pathlib` for filesystem paths, `PurePosixPath` for URLs, dataclasses for data, no module-level mutable state, no `print()` in library code (return data / use the diagnostics collector; only `cli.py` writes to the terminal). `ruff check` and `ruff format --check` must pass.
5. **Determinism:** sort every directory listing and every dict you iterate for output. No timestamps, random ids, or absolute paths in generated HTML.
6. **Tests ship with the code.** Every prompt adds or extends pytest tests. Run `pytest -q` and `ruff check .` before every commit. Do not commit with failing tests.
7. **Git:** Conventional Commits (`feat:`, `fix:`, `test:`, `docs:`, `chore:`), one logical commit at a time, push to `origin main` after each prompt completes. Never force-push. Never commit `_site/`, `.venv/`, or build artifacts.
8. **Ambiguity rule:** pick the simplest behaviour that satisfies the Principles, add a one-line entry to `docs/decisions.md` (`date · decision · why`), and continue. Only stop and ask if you are fully blocked.
9. **Windows/macOS/Linux:** never build URLs with `os.path.join`; use `Path.as_posix()` / `PurePosixPath`; compare paths case-sensitively on purpose and emit `MD2S006` for mismatches.
10. **End every prompt with a report:** what you built, files touched, test + lint results, deviations from the prompt/PRD (with reasons), open questions, and the exact commit hashes pushed.

## Repository layout (target)

```
md2site/
├─ pyproject.toml            README.md   LICENSE   CHANGELOG.md   AGENTS.md
├─ .github/workflows/ci.yml
├─ docs/                     # dogfood: md2site documents itself; built with md2site
│  ├─ index.md  PRD.md  decisions.md  TODO.md  …
│  └─ assets/md2site-overview.jpg
├─ src/md2site/
│  ├─ __init__.py  __main__.py  cli.py
│  ├─ config.py  model.py  paths.py  frontmatter.py  titles.py  slug.py
│  ├─ scanner.py  nav.py
│  ├─ markdown.py            # engine, alerts, fences, headings, text extraction
│  ├─ links.py  wikilinks.py  diagnostics.py
│  ├─ render.py  search.py  assets.py  build.py
│  ├─ init_cmd.py  server.py  watcher.py  hook.py
│  ├─ templates/             # jinja2: base.html page.html partials/*.html
│  ├─ static/                # css/ js/ vendor/mermaid.min.js
│  └─ skill/SKILL.md
└─ tests/  (fixtures/, golden/, unit tests, test_perf.py, test_site_crawl.py)
```

## Shared data model (keep names consistent across prompts)

```python
@dataclass(frozen=True)
class Heading:      level: int; text: str; id: str

@dataclass
class Page:
    src: Path                 # absolute source path
    rel: PurePosixPath        # path relative to docs_dir, e.g. guide/setup.md
    out_rel: PurePosixPath    # e.g. guide/setup.html  (index pages -> .../index.html)
    title: str; order: float | None; hidden: bool; draft: bool
    aliases: tuple[str, ...]; tags: tuple[str, ...]
    meta: dict                # raw front matter
    headings: list[Heading]   # filled after parse
    tokens: list              # markdown-it tokens (rewritten by links.py before render)
    text: str                 # plain text for search

@dataclass
class NavNode:      label: str; page: Page | None; children: list["NavNode"]; is_dir: bool

@dataclass(frozen=True)
class Diagnostic:   level: str; code: str; file: str; line: int | None
                    message: str; target: str | None = None; suggestion: str | None = None

@dataclass
class Site:         config: Config; pages: list[Page]; nav: list[NavNode]
                    by_rel: dict; assets: list["AssetCopy"]; diagnostics: list[Diagnostic]
```

## Pipeline (two-pass; do not collapse it)

`scan → parse (tokens + headings, no link rewriting) → index (titles, aliases, heading ids, wikilink table) → resolve (rewrite links in tokens, collect assets + diagnostics) → render (jinja) → emit (hash-skip unchanged files)`

`check` runs everything up to and including *resolve*; `build` runs all stages; `watch` re-runs the minimum necessary.

## Definition of done (every prompt)
Acceptance criteria in the prompt all checked · tests green · `ruff` clean · no new dependency without a `docs/decisions.md` entry · committed and pushed · report delivered.
