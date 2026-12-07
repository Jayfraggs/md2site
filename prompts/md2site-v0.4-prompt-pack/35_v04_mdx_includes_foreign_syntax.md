# Prompt 35 — MDX-lite, include directives, foreign-syntax detection

**Goal:** stop failing silently on the three biggest "this isn't plain Markdown" families: MDX (`docusaurus/website/docs`: 89 `.mdx` files → **zero pages, no message**), mdBook includes (`rust-lang/book`: **707** `{{#include}}`/`{{#rustdoc_include}}` lines in 72 files render as literal text), and template languages (Jekyll Liquid: 361 lines in 39 files). Support what is feasible, detect and report the rest.
**Depends on:** 31, 32, 34 (info level). **Read first:** `AGENTS.md`, `00_V04_CONTEXT.md`, `PRD_v0.4_delta.md` §3 (`mdx`, `includes`), §4 (`MD2S016/017`), §5 (MDX placeholder, tabs contract); fixtures `mdx_like`, `mdbook_like`.
**Modules you own:** `scanner.py` (`.mdx`), new `mdx.py`, new `includes.py`, new `foreign.py`, `markdown.py` (hooks), `links.py` (page extensions), `search.py`/`llms.py`/`graph.py` (treat `.mdx` pages as pages), `watcher.py` (include dependencies).
**Time box:** ~4 h.

## Part A — MDX-lite (`mdx: true`, default)
1. **Scan `.mdx`** like `.md` (title precedence, front matter, nav, search, graph, tags, sitemap). Output `foo.mdx → foo.html`. Link resolution treats `.mdx` as a page extension (`./intro`, `./intro.mdx`, `/guide/intro.html` all resolve; clean-link probing order: `.md`, `.mdx`, `.markdown`, then directories).
2. **Preprocess before Markdown parsing** (bounded, linear, outside fenced code):
   - strip top-level `import … from '…';`/`import '…';` lines and top-level `export …` statements, including multi-line `export const x = { … }` (track `{ } [ ] ( )` depth with a cap of 10,000 lines; unterminated → keep text, emit `MD2S016`);
   - `{/* comment */}` is removed; other `{expression}` text stays **literal** and escaped (never evaluated);
   - JSX: block-level `<Name …> … </Name>` becomes `<div class="mdx-component" data-component="Name">` with the **children parsed as Markdown** (blank-line rule: indented children are de-indented); self-closing/inline components become `<span class="mdx-component" data-component="Name"></span>` (a `<div>` when alone on the line); attributes are dropped except string literals exposed as `data-prop-<name>` (escaped, ≤ 200 chars); nesting depth cap 20.
   - **Docusaurus `<Tabs>`/`<TabItem value label>`** → the tabs contract (PRD v0.3 §5; label from `label`, else `value`); `<details>/<summary>` pass through; `:::note` containers already work.
   - Intrinsic HTML tags (`div`, `span`, `img`, `br`, `details`, …) are **not** components and stay raw HTML (subject to `html_policy`).
3. Every `.mdx` file that contained imports/exports/unknown components emits one `MD2S016` **info** with the component names and the first line number. The Prompt-31 "N `.mdx` files were not built" notice disappears.

## Part B — include directives (`includes.enabled`)
4. **Syntax:** mdBook `{{#include path[:start[:end]]}}`, `{{#include path:anchor}}` (`ANCHOR: name` / `ANCHOR_END: name` comment markers), `{{#rustdoc_include path[:ranges]}}`, `{{#playground path}}`; pymdownx `--8<-- "path"` and `--8<-- "path:start:end"` (SHOULD). Line numbers are 1-based and inclusive; open-ended forms `:3`, `3:`, `:`.
5. **Semantics:** textual inclusion **before** Markdown parsing so the directive can sit inside a fence. `rustdoc_include`: lines that are exactly `#` or start with `# ` (rustdoc hidden lines) are omitted from the visible block (COULD: a toggle that reveals them; record the count in `data-hidden-lines`). Included text keeps its own line endings normalised; a trailing newline is trimmed once.
6. **Resolution & safety:** path roots, in order, from `includes.roots`: `file` (directory of the including file), `docs`, `repo`. The resolved real path must stay inside `repo_root` (symlinks resolved) — otherwise `MD2S017` ("outside repository"). Caps: `max_depth` (8) for nested includes of `.md` files, `max_bytes` per include (1 MB) and total per page (5 MB), 10,000 directives per page. **Cycle detection** → `MD2S017` naming the chain. Missing file/anchor/range → `MD2S017` at the directive's line; the directive line is replaced by nothing (never left as literal text) and an HTML comment-free marker is **not** emitted.
7. **Line mapping:** diagnostics raised inside included text point at the *including* line with a note `(via path:line)`; diagnostics for text in the main file keep original lines (maintain an offset map).
8. **Dependencies:** the build records include edges; `watch` and the Prompt-38 cache invalidate dependents when an included file changes. Cache parsed/ read content per build (10,000 includes of one file read it once).
9. **Disabled or unsupported directives** (`{{#template}}`, `{{#title}}`, `{{#extern}}`) → `MD2S016` info and left as literal text.

## Part C — foreign-syntax detection (`foreign.py`)
10. Detectors (outside code, per page, linear): Liquid (`{%…%}`, `{{ site.… }}`/`{{ page.… }}`/`{{ include … }}`), Hugo shortcodes (`{{< … >}}`, `{{% … %}}`), mdBook directives not implemented, JSX in `.md`, MyST/Sphinx roles/directives (``{role}`…` ``, `` ```{directive} ``), Docsify comments, Kramdown `{::options}`. One `MD2S016` **info** per page per family with count and first line; **never transforms**. Detectors register with the `doctor` aggregator from Prompt 34 and honour `foreign_syntax_warnings: false`.

## Tests
- Manifests `mdx_like` and the `includes` cases of `mdbook_like` pass → register `mdx`, `mdx_tabs`, `includes`.
- Unit tests: ESM stripping (single/multi-line, comments, template literals, `export default`), JSX nesting, self-closing, attributes with `>` in strings, fragments `<>…</>`, tabs with missing labels, code fences containing `import`/`<Tabs>`; include ranges matrix (`:2:2`, `2:`, `:3`, anchors, nested anchors, missing end), roots order, symlink escape, cycles (A→B→A, self), depth bomb, size caps, CRLF, hidden-line stripping, directive inside/outside fences, 10,000 includes of one file (cache hit test).
- **Hostile/linearity:** register MDX scanner and include scanner in `test_redos.py` (`{{#include ` ×50k unclosed, `<A>` ×100k unbalanced, `{`×1M, `import ` ×200k, 1 MB single-line JSX); add adversarial rows (`mdx_100k`, `include_storm`, `include_depth_bomb`, `include_cycle_ring_1000`); Hypothesis strategies gain MDX/include fragments; escaping property for component names/props (`<script>` in a prop).
- **Real-world:** `docusaurus` pages > 0 and `<Tabs`/`import` leaks = 0; `rust-book` `{{#` leaks = 0 (the `listings/` directory sits at the repo root — this exercises repo-root includes; record the include-failure count, which must be explained); ratchet diff only decreases; `jekyll` reports Liquid tallies as `info`.

## Acceptance criteria
- [ ] `mdx_like` and `mdbook_like` (`includes`, `mdx`) pass; features registered.
- [ ] `docusaurus/website/docs` builds 89 pages (Tabs rendered as tabs), `rust-book` renders all 707 directives or reports each failure as `MD2S017` (numbers in report).
- [ ] No directive or construct is silently dropped: each unsupported one yields `MD2S016`.
- [ ] Include safety tests prove no read outside `repo_root`.
- [ ] `ruff` + tests + stress quick + browser green; `md2site build docs --strict` clean.

## Out of scope
Evaluating JavaScript/JSX, importing MDX modules, Liquid/Hugo execution, rustdoc test attributes, Handlebars templates.

## Commit / handoff
`feat(mdx): scan and render mdx-lite`, `feat(includes): include directives with caps and cycles`, `feat(foreign): syntax detectors` → push → report (per-corpus before/after, include failure list).
