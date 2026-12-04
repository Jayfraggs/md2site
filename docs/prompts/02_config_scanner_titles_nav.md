# Prompt 02 — Config, scanner, front matter, titles, ordering, navigation

**Goal:** turn a directory of Markdown into a sorted list of `Page` objects and a navigation tree, plus the path/URL helpers every later stage needs. No Markdown rendering yet.
**Depends on:** 01. **Read first:** `AGENTS.md`, `PRD_v1.2.md` §5, §6.1, §6.2, §7.
**Time box:** ~75 min.

## Modules you own
`config.py`, `model.py`, `paths.py`, `frontmatter.py`, `titles.py`, `slug.py`, `scanner.py`, `nav.py`.

## Tasks
1. **`model.py`:** implement the dataclasses from the master context (`Heading`, `Page`, `NavNode`, `Diagnostic`, `Site`, `AssetCopy(src, dest_rel)`).
2. **`config.py`:**
   - `Config` dataclass with every key in PRD §7, typed, with defaults.
   - `load_config(path_or_dir) -> Config`: finds `md2site.config.json` in the given dir (no walking upward), deep-merges onto defaults, resolves `docs_dir`/`output_dir` relative to the **config file's directory**, resolves `repo_root: "auto"` to the nearest ancestor containing `.git` (else the config dir).
   - Zero-config: no file → defaults with `docs_dir = PATH`.
   - Validation: wrong types or invalid enum values (`source_link_mode`, `theme.default_mode`) raise `ConfigError` with a message naming the key. Unknown keys → collected as warnings (returned, not printed).
3. **`paths.py`** (pure functions, heavily tested):
   - `out_rel_for(rel_md: PurePosixPath) -> PurePosixPath` (`a/b.md → a/b.html`; `index.md`/`README.md` → `index.html` in that folder; if both exist `index.md` wins and `README.md` becomes `README.html` with an `MD2S008`-style note returned to the caller).
   - `root_prefix(out_rel) -> str` (`index.html → "./"`, `a/b.html → "../"`, `a/b/c.html → "../../"`).
   - `rel_url(from_out: PurePosixPath, to_out: PurePosixPath) -> str` — relative URL between two output files (never starts with `/`; uses `./` for same dir; percent-encodes path segments with `urllib.parse.quote`, keeping `/`).
4. **`frontmatter.py`:** `split_front_matter(text) -> (meta: dict, body: str, body_line_offset: int, error: str | None)`. Supports the YAML **subset** in PRD §6.2 only (scalars, quoted strings, booleans, ints, inline lists, block lists). Must tolerate BOM and CRLF. On anything unparseable return `error` (caller emits `MD2S009`) and treat the page as having empty meta. **No PyYAML.**
5. **`slug.py`:** GitHub-compatible heading slugger (lowercase; strip punctuation except `-` and `_`; spaces → `-`; unicode letters kept; per-document duplicate suffixes `-1`, `-2`). API: `class Slugger: def slug(self, text: str) -> str`.
6. **`titles.py`:** `humanize(name: str) -> str` per PRD §6.2 (strip numeric prefix, `_`/`-` → space, Title Case, keep acronym list uppercase). `extract_h1(body: str) -> str | None` that **ignores `#` lines inside fenced code blocks**. `page_title(meta, body, filename)` applying the precedence rules.
7. **`scanner.py`:** `scan(config) -> tuple[list[Page], list[Diagnostic]]`:
   - Walk `docs_dir` with `os.scandir`, sorted; skip default excludes + config `exclude` globs (match against posix path relative to `docs_dir`) + the output dir; follow no symlinks to directories (avoid loops), but allow symlinked files.
   - Include `*.md` and `*.markdown`. Read as UTF-8 (`utf-8-sig`), tolerate decode errors with `errors="replace"` and a warning.
   - Apply `draft`/`hidden` flags; drafts are dropped unless an `include_drafts` argument is true.
   - Detect output-path collisions (e.g. `a.md` and `a.markdown`) → `MD2S008`.
8. **`nav.py`:** `build_nav(pages) -> list[NavNode]` with the ordering rules from PRD §6.2 (`order` → numeric prefix → case-insensitive name; index page becomes the folder's landing page; `hidden` pages excluded). Also `flatten(nav) -> list[Page]` (document order, for prev/next), and `breadcrumbs(nav, page) -> list[tuple[str, Page | None]]`.

## Tests (pytest, no browser)
- `humanize`: `01_getting-started → Getting Started`, `api_reference → API Reference`, `2-quick start → Quick Start`, unicode names.
- `extract_h1` ignores a `# not a title` inside a fenced block; picks the first real H1.
- Front-matter parser: all supported shapes, BOM, CRLF, malformed input → error not exception.
- Slugger: duplicates, punctuation, unicode, emoji.
- `paths`: parametrized table for `out_rel_for`, `root_prefix`, `rel_url` including spaces/unicode and sibling/parent/child cases.
- Scanner/nav on a tmp-path tree: nesting, numeric prefixes, `index.md` vs `README.md`, hidden/draft, excludes, output-dir exclusion when `output_dir` is inside `docs_dir`, symlink loop safety, collision diagnostic.
- Config: defaults, merge, relative path resolution, `repo_root: auto`, validation errors.

## Acceptance criteria
- [ ] A throwaway script `python -c "from md2site.config import load_config; …"` prints the sorted nav tree of a sample folder.
- [ ] All unit tests pass; `ruff` clean.
- [ ] Output of scan + nav is identical across two runs (determinism test).
- [ ] No module imports anything outside the allowed dependency list.

## Out of scope
Markdown parsing, link rewriting, HTML, CSS, CLI behaviour (leave stubs).

## Commit / handoff
Small commits per module are fine. Push, then report.
