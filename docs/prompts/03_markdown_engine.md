# Prompt 03 — Markdown engine

**Goal:** parse each page into tokens + headings + plain text, and render tokens to HTML — as **two separate steps**, so Prompt 04 can rewrite links between parse and render.
**Depends on:** 02. **Read first:** `AGENTS.md`, `PRD_v1.2.md` §6.2 (anchors/TOC), §6.5 (Pygments), §6.6.
**Time box:** ~75 min.

## Modules you own
`markdown.py` (+ small helpers it needs). Do not touch link logic.

## Tasks
1. **Engine factory** `make_engine(config) -> MarkdownIt`:
   - `MarkdownIt("commonmark", {"html": config.allow_html})` then `.enable(["table", "strikethrough"])`. (Avoid the `gfm-like` preset: it pulls in `linkify-it-py`, which is not an allowed dependency.)
   - Plugins from `mdit-py-plugins`: `front_matter_plugin` (so the block is skipped cleanly), `footnote_plugin`, `tasklists_plugin` (render `<input type="checkbox" disabled>`).
   - Reuse **one** engine instance per build (performance).
2. **`parse(page, text, engine) -> None`** fills `page.tokens`, `page.headings`, `page.text`:
   - Tokenize `body` only (front matter already split in Prompt 02). Keep token `.map` line numbers **offset by `body_line_offset`** so line numbers refer to the original file.
   - **Heading ids:** a core rule assigns an `id` to every `heading_open` using `Slugger` (per document). Collect `Heading(level, text, id)` for all levels; the TOC will use H2/H3.
   - **Heading anchors:** render a `<a class="anchor" href="#id" aria-label="Link to this section">#</a>` inside headings (CSS will reveal on hover — Prompt 05).
   - **Plain text for search:** walk inline tokens, drop code fences and HTML, collapse whitespace; no truncation here (Prompt 06 truncates).
3. **GitHub-style alerts:** a core rule that detects a blockquote whose first paragraph starts with `[!NOTE]`, `[!TIP]`, `[!IMPORTANT]`, `[!WARNING]`, `[!CAUTION]` (case-insensitive), strips the marker, and renders `<div class="callout callout-note" role="note"><p class="callout-title">Note</p>…</div>`. Plain blockquotes stay blockquotes. Nested content (lists, code) inside alerts must work.
4. **Fence renderer** (override `fence`):
   - ` ```mermaid ` → `<pre class="mermaid" data-src="…escaped…">escaped source</pre>` and set `page.meta["_has_mermaid"] = True` (internal flag, not user-visible).
   - Known language → Pygments `HtmlFormatter(nowrap=False, cssclass="highlight")` output inside `<div class="code-block" data-lang="python">…</div>`. Unknown/empty language → escaped `<pre><code>` in the same wrapper. **Cache lexers** by name.
   - Never emit a Copy button in markup (JS attaches it — Prompt 05) but keep a single `<pre>` per block so JS can find it.
   - Support `{3,}` fences and `~~~`; info strings like `python title="x"` use only the first word as the language.
5. **Tables** are wrapped in `<div class="table-wrap">…</div>` (horizontal overflow handled in CSS).
6. **Pygments CSS helper** `pygments_css(light: str, dark: str) -> str` returning two scoped stylesheets: `[data-theme="light"] .highlight …` and `[data-theme="dark"] .highlight …`. Validate style names; invalid → `ConfigError`-style message listing a few valid names.
7. **`render(page, engine) -> str`** renders `page.tokens` to the article body HTML. Must be callable repeatedly (no mutation of tokens during render).
8. **External-link marking is NOT done here** (Prompt 04). Leave `link_open` tokens untouched.

## Tests
- Snapshot-style assertions (string contains/regex, not brittle full-page goldens) for: headings with ids and anchors, duplicate headings (`-1`), every alert type, nested alert content, task lists, footnotes, tables wrapped, fences (python, unknown lang, no lang, mermaid, tilde fences), raw HTML allowed vs disallowed (`allow_html=False` escapes it).
- Line-number test: a heading on line 40 of a file with 6 lines of front matter reports `map[0] + offset` correctly.
- `# comment` inside a fenced block does not become a heading.
- Plain-text extraction excludes code and HTML.
- `pygments_css` contains both scopes; bad style name errors helpfully.
- Determinism: render twice → identical strings.

## Acceptance criteria
- [ ] `parse` then `render` on a rich sample file yields valid, escaped HTML (no unescaped user text).
- [ ] Zero client-side JS is needed for syntax highlighting.
- [ ] `ruff` + tests green; no new dependency.

## Out of scope
Link rewriting, templates, CSS/JS files, search, Mermaid JS (only the markup).

## Commit / handoff
`feat(markdown): engine, alerts, fences, anchors` → push → report.
