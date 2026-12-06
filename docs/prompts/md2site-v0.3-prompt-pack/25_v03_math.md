# Prompt 25 — Math (KaTeX, MathML output)

**Goal:** `$…$`, `$$…$$`, `\(…\)`, `\[…\]` and ```` ```math ```` render as real math, offline, from `file://`, with no fonts and no JavaScript cost on pages that don't use math.
**Depends on:** 23–24. **Read first:** `AGENTS.md`, `00_V03_CONTEXT.md`, `PRD_v0.3_delta.md` §3 (`math`), §4 (`MD2S014`), **§5 (math markup contract)**, §6.
**Modules you own:** new `ext_math.py`, `markdown.py` (registration), `static/js/math-init.js`, `static/vendor/katex.min.js`, `static/css/md2site.css` (math bits), `assets.py` (conditional emit), `THIRD_PARTY_LICENSES.md`, `tests/fixtures/math_corpus.md`.
**Time box:** ~2.5 h.

## Design decision (record it in `docs/decisions.md`)
Render **client-side with vendored KaTeX in MathML-only mode** (`output: "mathml"`). Why: (a) the build stays pure Python with no JS runtime or new dependency; (b) MathML needs **no web fonts** — important because Firefox blocks `@font-face` files loaded from a *parent* directory under `file://`, which our nested pages would trigger; (c) MathML inherits `color`, so dark mode works for free; (d) KaTeX fidelity is high. Alternative considered: build-time conversion with a pure-Python LaTeX→MathML package (rejected: new runtime dependency, lower macro coverage). `htmlAndMathml` output (needs fonts) is a non-goal for v0.3.

## Tasks
1. **Parsing (`ext_math.py`).** Check `mdit_py_plugins.dollarmath` and `amsmath` first; use them if — with `allow_digits=False` and no-space-after-opening rules — they pass the manifest **and** the linearity tests; otherwise write linear-time inline/block rules.
   - Rules (pandoc-style): opening `$` is not followed by whitespace; closing `$` is not preceded by whitespace and not followed by a digit; `\$` is a literal dollar; `$$…$$` may span lines and be inline-start (`$$x$$`); code spans and fences are never touched; `$` inside links/URLs/HTML is untouched. `\(…\)` and `\[…\]` are **SHOULD** — if implemented they must be registered **before** the escape rule. ```` ```math ```` fences render as display math (**SHOULD**).
   - Math inside list items, blockquotes, table cells (`|x|` pipes inside math must not split cells — test it), headings (not in TOC text as raw TeX; use the plain TeX source), footnotes.
   - Markup per PRD §5: `<span class="math math-inline">TEX</span>` / `<div class="math math-display">TEX</div>`, TeX HTML-escaped, set internal flag `_has_math` on the page.
2. **`math.max_length` (default 4000):** longer expressions stay literal text and emit `MD2S014` (file, line). This also bounds client-side cost.
3. **Vendoring:** pick the **latest KaTeX release that is ≥ 14 days old** (`npm view katex versions`), pin the exact version, copy `dist/katex.min.js` (UMD) to `static/vendor/`, record version, source URL and SHA-256 in `THIRD_PARTY_LICENSES.md` with the MIT license text. No CDN, no CSS file, no fonts.
4. **Emission:** `assets.py` copies `vendor/katex.min.js` and `math-init.js` into `_site/assets/` **only if at least one page has math** (like Mermaid); pages with math include the two scripts (vendor first, then init, both `defer`) with correct relative paths at any depth. `math.enabled: false` disables parsing entirely (dollars stay literal) and never emits the scripts.
5. **`math-init.js`:** for each `.math:not([data-rendered])`: `katex.render(el.textContent, el, {displayMode: el.classList.contains("math-display"), output: "mathml", throwOnError: false, trust: false, strict: "ignore", maxExpand: 1000, maxSize: 20})`; set `data-rendered`; wrap per-element in try/catch and on failure keep the TeX source with a `title` holding the error. Render in batches of ~50 per animation frame / `requestIdleCallback` so pages with hundreds of formulas stay responsive. Dispatch no network requests.
6. **CSS:** `math { color: inherit }`; `.math-display { display:block; overflow-x:auto; text-align:center; margin:1em 0 }`; no-JS fallback `.math:not([data-rendered]) { font-family: var(--font-mono); white-space: pre-wrap }`; print-friendly.
7. **Search:** TeX source is **excluded** from the search body by default (noise) — but surrounding prose stays indexed.
8. **Corpus:** `tests/fixtures/math_corpus.md` with ≥ 25 formulas that exercise KaTeX features and typical engineering use: fractions, roots, sums/integrals with limits, `\begin{aligned}`/`cases`/`bmatrix`, `\mathbb{R}^{n\times m}`, `\nabla`, `\text{}`, vectors/hats/dots, **rotation matrices `R_z(\theta)`, a Denavit–Hartenberg transform, a manipulator Jacobian, quaternion multiplication, a Kalman update step, scaled dot-product attention `\mathrm{softmax}(QK^\top/\sqrt{d_k})V`, cross-entropy loss**. Assert the parsed markup count; with Playwright available, assert every `.math` becomes a `<math>` element with zero console errors.
9. **COULD:** `math.macros` mapping (`{"\\R": "\\mathbb{R}"}`) passed to KaTeX.
10. **Docs:** `docs/markdown-extensions.md` math section (delimiter rules, escaping dollars, size limit, offline/MathML rationale, browser support note: current Chrome/Edge, Firefox, Safari), `docs/configuration.md`, `CHANGELOG.md`.

## Tests
- Manifest `math` cases pass (`$5 and $10` untouched, `\$` literal, code span and fence untouched, two display blocks, scripts present only on math pages).
- Unit tests: every delimiter edge (adjacent `$$`, `$ x$`, `$x $`, `$x$5`, unmatched `$`, `$` in URLs/HTML attributes), multiline display, nested in lists/quotes/tables/footnotes, `max_length` boundary (4000 vs 4001) with `MD2S014` line numbers, `math.enabled:false`, escaping property (TeX containing `<script>`, `&`, quotes must stay inert text).
- **Linearity:** register math rules in `test_redos.py` (`$` ×100k, `$$` ×50k, `\(` ×50k, `\begin{` ×30k unclosed, `{` ×1M within a 4000+ char cap, alternating `$ `). Extend the stress corpus and Hypothesis strategies with math fragments.
- Crawler/principle scan: no root-absolute URLs, no external hosts; vendor file absent on math-free sites.
- **Real-world:** rerun `-m realworld --update-baseline` (math-bearing corpora, if any, must show 0 unrendered `$…$` pages; only decreases).

## Acceptance criteria
- [ ] Manifest `math` group passes; `math` registered in `tests/implemented_features.txt`.
- [ ] Math corpus renders offline from `file://` in Chromium and Firefox (checklist items in report; browser test or manual with screenshots described).
- [ ] Math-free pages and sites are byte-identical to before; wheel size increase reported (KaTeX bundle).
- [ ] Linearity, stress quick, `ruff`, tests all green; `md2site build docs --strict` clean.

## Out of scope
HTML+font KaTeX output, server-side rendering, MathJax, chemistry (`mhchem`) extensions, equation numbering/cross-references.

## Commit / handoff
`feat(math): parse $ and $$ with limits`, `feat(math): vendored KaTeX MathML rendering` → push → report (decision record, vendored version + size, corpus evidence).
