# Prompt 45 — Component foundation, badges, bracketed spans, TL;DR

**Goal:** lay the groundwork every later v0.5 component stands on — the **component catalog**, the conditional-JS mechanism, theme tokens, the accessibility/contrast harness — and ship the two smallest components: **badges** (via bracketed spans) and the **TL;DR** box.
**Depends on:** v0.4 `main`. **Read first:** `AGENTS.md`, `00_V05_CONTEXT.md`, `PRD_v0.5_delta.md` §2, §4, §5 (bracketed span, TL;DR), §7; `findings/V04_GAPS_FROM_HTML_EFFECTIVENESS.md`; `attrs.py` and `ext_blocks.py` from v0.4.
**Modules you own:** new `components.py` (catalog), `attrs.py` (bracketed spans), `ext_blocks.py` (TL;DR container), `render.py`/`templates/base.html` (conditional `components.js`), `static/css/md2site.css` (tokens + badge/tldr), new `static/js/components.js` (empty shell + helper namespace), `tests/test_theme_contrast.py`, `tests/test_fixture_manifests.py`, `tests/implemented_features.txt`, `diagnostics_catalog.py`, `cli.py` (`components`).
**Time box:** ~3 h.

## Tasks
1. **Install the v0.5 fixtures.** Copy `fixtures/*` (six folders) from this pack into `tests/fixtures/` verbatim; port the `search_index` case type from `fixtures/run_manifest.py` into `tests/test_fixture_manifests.py`. **Reproduce the starting baseline** from `fixtures/README.md` before changing product code and paste it in the report.
2. **Component catalog (`components.py`).** A dataclass `Component(name, tier, kind, syntax, example, contract, config_keys, needs_js, a11y, search_text, since)` plus a registry; register every v0.5 component **now** as `planned` (names in `00_V05_CONTEXT.md` rule 8) so later prompts flip them to `shipped` with their real example/contract. Generate from it: `docs/components.md` (one section per component: purpose, syntax, rendered contract, config, a11y notes, JS requirement); `md2site components` (list), `md2site components NAME` (detail), `--json` (for agents; additive schema in `docs/schema/components-output.schema.json`). A test fails if `docs/components.md` is stale (same mechanism as `docs/diagnostics.md`).
3. **Diagnostics catalog:** add `MD2S023`–`MD2S027` (PRD §4) with cause/example/fix/level; regenerate `docs/diagnostics.md`; update `explain`.
4. **Conditional JS mechanism.** Introduce a per-page flag set (`page.needs`: e.g. `components-js`) that component renderers can set. `components.js` is emitted into `assets/` **only if any page needs it** and included (`defer`) **only on pages that need it**, after `app.js`. It exposes one namespace, `window.md2site`, with `copyText(text, announceEl?)` (Clipboard API with `execCommand` fallback, `aria-live` announcement — extract the logic from the existing code-copy button rather than duplicating it) and an `onReady(fn)` helper. Pages without flagged components must emit **no** new script tag and no new markup.
5. **Theme tokens + CSS.** Add semantic tokens in the generated `:root`/`[data-theme="dark"]` block: `--badge-{neutral,info,success,warning,danger,accent}-{bg,fg,border}`, `--surface-raised`, `--chart-1…--chart-8` (a colour-blind-safe palette, e.g. Okabe–Ito-derived, tuned per theme), `--tldr-bg/-border`. Put new rules in a clearly delimited `/* components */` section; keep growth ≤ 4 KB in this prompt (total budget PRD §7). Support `forced-colors` (badges keep a visible border), `prefers-reduced-motion`, and print (badges print with border; no background reliance).
6. **Bracketed spans.** Extend the Prompt-32 attribute parser: `[text]{ … }` becomes a `<span>` **only if** the braces hold a valid attribute list that contains at least one `.class` or `#id` token — so `array[0]{x}` and `[just brackets]` stay literal. A `[text]` that matches a link reference definition is a link (the attr list then attaches to the link as before). Never inside code; may appear in headings, list items, table cells, emphasis; may not nest inside another bracketed span. Same allowlist/`MD2S021` behaviour as attr lists (`[x]{.badge onclick=alert(1)}` → class kept, `onclick` dropped and reported). Hand-written linear scanner (find the closing `]` once, bounded scan to `}`; cap total attr text at 2 KB).
7. **Badges.** `.badge` plus an optional variant class → `<span class="badge badge-VARIANT">` (default `neutral`; variants per PRD §5); other classes follow the variant. Text is never colour-only (the variant name is not the only signal — authors supply the word; document guidance). Contrast tests (below).
8. **TL;DR.** `::: tldr [Title]` container → the contract in PRD §5 (use the v0.4 container machinery; MD2S025 only for an empty box); front-matter `tldr:` (string, may contain inline Markdown) renders the same box right after the page `<h1>` unless the body already contains a `::: tldr`. The box text is included in search; it is **not** repeated into `description` unless no description exists (then it's the preferred source for the meta description).
9. **Docs:** `docs/markdown-extensions.md` (bracketed spans, badges, TL;DR), `docs/components.md` (generated), `docs/theming.md` (new tokens), `docs/configuration.md`, `CHANGELOG.md`.

## Tests
- Manifest `components_basic`: all `badges` and `tldr` cases pass → register `badges`, `tldr`.
- Unit table (≥ 30 rows) for the bracketed-span grammar: valid/invalid attr lists, `[a]{.x}[b]{.y}` adjacency, escaped brackets `\[x\]{.y}`, nested brackets, link reference collisions, links containing spans, spans in headings/TOC (TOC text excludes decoration but keeps words), `{`-only text, CRLF, emoji, 2 KB cap, unterminated forms.
- **Catalog tests:** every registered component has a contract string and an example that **renders without diagnostics** (example is built through the real pipeline in a test); generated docs/CLI/JSON are in sync.
- **Contrast** (extend the v0.3 harness): each badge variant text-on-background ≥ 4.5:1 in light and dark; border vs page background ≥ 3:1; TL;DR text/border; `--chart-1…8` vs both backgrounds ≥ 3:1 and pairwise distinguishable (ΔE-like check or documented palette source).
- **Zero cost:** build every v0.4 fixture with the new code and assert byte-identical output; assert no `components.js` emitted when unused.
- **Linearity/hostile:** register the bracketed-span scanner in `test_redos.py` (`[` ×500k, `]{.` ×200k, `{.a` ×500k unclosed, alternating forms); add adversarial rows (`spans_100k`, `badge_storm_10k`); Hypothesis strategies gain spans/TL;DR; escaping property for class tokens and ids.
- **Browser/a11y (Prompt 30 suite):** a page with all six badge variants and a TL;DR passes axe in both themes; forced-colors emulation keeps badges visible.

## Acceptance criteria
- [ ] Baseline reproduced; `badges` + `tldr` manifest cases pass; features registered.
- [ ] `md2site components` / `--json` work; `docs/components.md` generated and in the nav.
- [ ] Pages without new constructs are byte-identical to 0.4.0 (evidence in report); no `components.js` unless needed.
- [ ] Contrast and axe checks green; CSS growth ≤ 4 KB.
- [ ] `ruff` + tests + stress quick + browser green; `md2site build docs --strict` clean.

## Out of scope
Every other component (46–52), `md2site new` (53), charts, JS behaviours beyond the helper namespace.

## Commit / handoff
`test: v0.5 fixtures and search_index case`, `feat(components): catalog and cli`, `feat(markdown): bracketed spans and badges`, `feat(components): tl;dr` → push (via `git commit -F`) → report (baseline, byte-identity proof, CSS size, contrast table).
