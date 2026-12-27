# md2site — PRD delta for the final release (builds on PRD v1.2 + v0.2–v0.5)

Authoritative for this pack. Tiers: **MUST / SHOULD / COULD**. "0.5.0" = the release produced by the v0.5 pack.

## 1. Goals
1. Four finishing features: per-line **code annotations**, **Mermaid click-through**, a **generated design-system page** (with token export and contrast linting), and an **experimental sandboxed widget API**.
2. **Stabilize**: declare what is public, freeze it, and test the freeze.
3. **Hand off**: a maintainer can resume the project (human or agent) from the repo alone.

## 2. Principles added
16. **Interactions are build-validated.** Links in diagrams, note terms and widget parameters are checked at build time like any other reference.
17. **Run-untrusted-code only in a cage.** Anything that executes author JavaScript runs in a sandboxed, CSP-locked iframe and talks to the page only through a validated protocol.
18. **Public surface = tested surface.** Everything promised stable has a contract test; everything else is labelled experimental or private.

## 3. Configuration additions (all optional; defaults shown)
| Key | Default | Meaning |
|---|---|---|
| `code_notation` | `{"markers": true, "notes": true}` | `[!code …]` markers and numbered note annotations |
| `mermaid_interactive` | `true` | build-time `click` handling + diagram notes |
| `design_system` | `{"contrast_policy": "info", "export": false, "pairs": []}` | `contrast_policy`: `off`/`info`/`warn`; `export: true` emits token files even without a design-system page; `pairs`: extra `{fg, bg, min}` contrast pairs |
| `widgets` | `{"enabled": "auto", "max_per_page": 20, "max_source_kb": 128, "state_max_kb": 32, "export_max_kb": 256, "height_min": 120, "height_max": 1200}` | `auto` = on unless `html_policy` is `sanitize`/`escape` |

CLI additions: `md2site tokens [--format json|css|md] [--out FILE]`, `md2site config-schema` (prints the JSON Schema for `md2site.config.json`, Prompt 60).

## 4. Diagnostics (existing `MD2S001`–`MD2S027` unchanged)
| Code | Level | Meaning |
|---|---|---|
| MD2S028 | info / warning | theme token pair below its required WCAG contrast (level from `design_system.contrast_policy`); message includes the pair, mode, ratio, required ratio and a suggested passing colour |
| MD2S029 | warning | widget error: bad/unknown parameter, height out of range, source over limit, whole-document body, bad `src` (**one diagnostic per fence**, listing every problem) |
| MD2S030 | info | interactive feature disabled or advisory: widget rendered as code (policy/config/CSP), widget code uses an unsupported API (`localStorage`, `fetch`, `<form>` without permission, remote URL) |
| MD2S031 | info | deprecated config key or value still accepted (names the replacement) |
Mermaid click/notes problems use `MD2S001` (broken target), `MD2S005` (bad anchor), `MD2S025` (rejected `call` click, unknown note term, malformed directive). Annotation problems use `MD2S025`.

## 5. Contracts (the fixtures assert these)
Elements the manifests **count** carry exactly the stated `class` value; extra hooks use `data-*`.

### Code markers and notes
- **Markers.** A marker is a code **comment** (determined from the Pygments token stream; text fallback only when no lexer exists) that is the **last thing on its line** and contains `[!code KIND]`. KIND ∈ `highlight` `++` `--` `warning` `error` `focus` (SHOULD: `KIND:N` = this line and the next N−1). The comment (and the whitespace before it) is removed. One marker per line; extra markers or an unknown KIND leave the comment **literal** and raise `MD2S025`. `[\!code ++]` renders literally as `[!code ++]`. Markers inside strings, template literals or mid-line comments are never touched.
- **Markup.** A block that uses any marker or note gets `data-notation="true"` on its `<div class="code-block">` (plus `data-has-focus="true"` when a `focus` marker exists), and **every line** of that block becomes `<span class="code-line" [data-kind="add|remove|warning|error|focus|highlight"]>…</span>`. `highlight` lines **also** contain the v0.3 `<span class="hll">` (so the `hll` contract holds). Existing `showLineNumbers`, `hl_lines`, `title` keep working. Copy-to-clipboard excludes `remove` lines, markers and line numbers.
- **Numbered notes.** Markers `(N)` (1–99) inside comments are recognised **only if the block is immediately followed by an ordered list** (the author's signal). A comment consisting only of markers (optionally followed by `!`) is removed entirely; a comment with other text stays, with `(N)` replaced. Each marker becomes `<span class="code-note-ref" data-note="N">N</span>` (JS upgrades it to a button). The block and its list are wrapped: `<div class="code-annotated"><div class="code-block" …>…</div><ol class="code-notes">…</ol></div>`. Marker numbers must all exist in the list and list items beyond the markers are allowed; a marker with no item ⇒ `MD2S025` at that code line. No list ⇒ `(N)` stays literal, no diagnostic.

### Mermaid interactions
- `click ID "target" ["tooltip"] [_self|_blank]` and `click ID href "target" …` are parsed at build time, removed from the diagram source, resolved through the normal link resolver (pages, anchors, clean links, aliases, artifacts, external) with diagnostics at the click line, and emitted as `data-links` JSON on the `<pre class="mermaid">` (`{"A":{"href":"steps.html#build","title":"Build step","target":"_self"}}`, sorted keys, relative hrefs). `click ID call …` / `click ID callbackName …` and any `javascript:`/`data:`/`vbscript:` target are **rejected** (`MD2S025`) and removed. `securityLevel` stays `"strict"`; the vendored Mermaid is not reconfigured.
- Notes: a fence whose info string contains `notes` and that is **immediately followed by a definition list** links each `<dt>` (node id, or exact node label) to its `<dd>`: `<pre class="mermaid" data-notes="ID">` and `<dl class="diagram-notes" id="ID">`. A `<dt>` that matches no node (when the build-time extractor is confident) ⇒ `MD2S025` at the term's line. Without JS the definition list is ordinary visible content.
- Runtime (JS): rendered node `<g>`s with links/notes get `role="link"`/`role="button"`, `tabindex="0"`, tooltips via `<title>`, visible focus, Enter/Space activation; behaviour survives theme re-render.

### Design system
- Container `::: design-system [all|colors|typography|spacing|components …]` → `<div class="design-system" data-sections="colors,typography,spacing,components">` with `<section class="ds-section" id="ds-colors|ds-typography|ds-spacing|ds-components">`.
- Swatch: `<figure class="ds-swatch" data-token="--accent">` with a `<div class="ds-chip" data-token="--accent" role="img" aria-label="--accent light #0e7490, dark #67e8f9">` and a caption listing the token name and **both** values as text (colour is never the only information).
- Contrast: `<table class="ds-contrast">` whose rows are `<tr data-pair="text-primary/bg-primary" data-pass="true|false">` with cells `<td class="ds-ratio" data-mode="light|dark">13.42:1</td>`; required ratios: 4.5 text, 3.0 graphics/borders.
- Typography: `<div class="ds-type-sample" data-level="h1…h6|body|code">` using the real CSS. Spacing/radius: `<div class="ds-scale">`.
- Components: `<div class="ds-specimen" data-component="callouts">` containing two wrappers `<div data-theme="light">…</div>` / `<div data-theme="dark">…</div>` rendered from the **catalog example** through the real pipeline. Theme CSS must therefore key off `[data-theme]` on *any* element, not only `<html>`.
- **Sources of truth:** the effective tokens = generated theme CSS variables (from `theme.*` config) ⊕ declarations in `:root` / `[data-theme="dark"]` rules of `custom.css` and local `extra_css` files (simple declaration scanner; `var()` references resolved with cycle detection; unresolvable values such as `color-mix()` are listed as "unresolved" with `MD2S030` info).
- **Exports** (emitted only when a design-system page exists or `design_system.export: true`): `assets/design-tokens.json` in the W3C Design Tokens (DTCG) shape — groups `color`, `font`, `dimension`; each token `{"$type": "color", "$value": "#0e7490", "$description": "…", "$extensions": {"md2site": {"css": "--accent", "dark": "#67e8f9"}}}` written with `json.dumps(indent=2, sort_keys=True, ensure_ascii=False)` — and `assets/design-tokens.css` (the effective `:root`/`[data-theme="dark"]` blocks). The page links them as `<a class="ds-download">Download tokens (JSON)</a>` / `(CSS)`.
- **Contrast lint** (`MD2S028`) covers the default pair list (text/bg, muted/bg, accent/bg for both backgrounds, code, links, six badge variants, five callout kinds, TL;DR, eight chart colours at 3:1) plus `design_system.pairs`; runs on every `check`/`build` unless `contrast_policy: "off"`. Suggestions come from a lightness search that preserves hue and saturation.

### Widgets (experimental)
- **Authoring:** ```` ```widget title="…" height=320 state=true export=markdown permissions=forms src=path id=my-id ````; body = an **HTML fragment** (a whole document is rejected with `MD2S029` — use a v0.5 HTML artifact for those). `height` px 120–1200 (default 240); `state` default false; `export` ∈ `none|text|markdown|json|csv` (default none); `permissions` ⊆ {`forms`}; `src` = docs-relative file ≤ `max_source_kb` replacing the body; unknown/invalid parameters, oversize source ⇒ one `MD2S029` per fence and the block renders as a normal code block.
- **Markup:** `<figure class="widget" data-widget-id="w-<8hex>" data-height="320">` + `<figcaption class="widget-title">` + `<iframe class="widget-frame" sandbox="allow-scripts" srcdoc="ESCAPED" title="TITLE" height="320" loading="lazy" referrerpolicy="no-referrer" allow="camera 'none'; microphone 'none'; geolocation 'none'; clipboard-read 'none'; clipboard-write 'none'; fullscreen 'none'; payment 'none'; usb 'none'">` + `<div class="widget-toolbar" hidden><button class="widget-copy" type="button" disabled>Copy result</button><button class="widget-download" type="button" disabled>Download</button><button class="widget-reset" type="button">Reset</button></div>` + `<details class="widget-source"><summary>Source</summary>…highlighted code…</details>` + `<noscript>`. Sandbox tokens: `allow-scripts` only (+ `allow-forms` with `permissions=forms`); **never** `allow-same-origin`, `allow-popups`, `allow-top-navigation*`, `allow-modals`, `allow-downloads`.
- **srcdoc** (HTML-escaped with quotes): `<!doctype html>` + `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:; connect-src 'none'; frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'">` + base stylesheet + `<script id="md2site-widget-sdk">…SDK…</script>` (in `<head>`, before author code) + the author fragment. When the **site** CSP is on (`csp: true`), srcdoc documents *inherit* it; Prompt 58 decides and records whether widget inline code is allowed via build-time hashes or whether widgets are disabled with `MD2S030`.
- **Protocol v1** (`postMessage`, envelope `{"__md2site": 1, "id": "w-…", "type": "…", "payload": {…}}`): widget→host `hello`, `ready`, `resize {height|"auto"}`, `setState {state}`, `export {text, filename?, mime?}`, `announce {text, politeness?}`; host→widget `init {state, theme:{mode, vars}}`, `theme {mode, vars}`, `state {state}` (after Reset). Host accepts a message only if `event.source` is that widget's `contentWindow`, `event.origin === "null"`, the envelope version/id/type match the allowlist and the payload passes the type's schema and size caps; otherwise ignore (count violations; ≥ 50 ⇒ bridge disabled with a visible notice). Token-bucket limit 20 msg/s (burst 40). State ≤ `state_max_kb` JSON, depth ≤ 8; export text ≤ `export_max_kb`; filename sanitised to `[A-Za-z0-9._-]{1,64}`; mime ∈ {`text/plain`, `text/markdown`, `application/json`, `text/csv`}.
- **SDK (in the widget):** `md2site.ready(cb)`, `getState()`, `setState(obj)` (debounced 250 ms), `resize(px|"auto")`, `export({text, filename, mime})` (stages a result; **the host's buttons perform clipboard/download on the user's click**), `announce(text)`, `theme` + `onTheme(cb)`. ≤ 4 KB minified.
- **Host:** state persisted in `localStorage` (`md2site-widget:<site_id>:<page>:<widget id>`), theme variables from a whitelist (≈ 20 tokens) mirrored into the frame, Reset clears state and sends `state`.

## 6. Tiers
| Area | MUST | SHOULD | COULD |
|---|---|---|---|
| Code annotations (55) | six marker kinds, escapes, numbered notes, copy rules, diagnostics | `KIND:N` ranges, popover notes | marker aliases (`// [!code ++]` ↔ `// +`) — **no** |
| Mermaid (56) | `click` links (flowchart/graph) resolved + safe, `call` rejected, notes deflist | state/class/ER diagrams, `_blank` | sequence/gantt |
| Design system (57) | tokens model, page, DTCG + CSS export, contrast lint with suggestions | `md2site tokens`, `pairs` config | md export |
| Widgets runtime (58) | fence → sandboxed iframe, CSP, SDK, bridge, state, export toolbar, policy | theme sync, announce | `permissions=forms` |
| Widgets hardening (59) | full adversarial suite on 3 engines, stress, lint hints, template + recipe, docs | CSP-on integration | — |
| Stabilization (60) | schemas, stability labels, contract goldens, deprecation plumbing, supply-chain checks, maintainer docs | Python 3.14 in CI | SBOM |
| Release (61) | audit, RC soak plan, final release, handoff doc | — | — |
Cut order if behind: COULD from the bottom, 57 SHOULDs, 56 SHOULDs. **Never cut:** 58, 59 (if widgets ship at all — otherwise cut both together and keep widgets out of the release), 60, 61.

## 7. Stability promise (version 1.0.0 — Jay decides at Prompt 61)
Covered by SemVer from the release that carries the promise: CLI commands/flags/exit codes · `md2site.config.json` keys (types, defaults, validation) · front-matter keys · diagnostic **codes and meanings** and the `check --json`/`doctor --json`/`components --json` schemas (`"version": 1`, additive-only) · Markdown extension **syntax** · the **markup contracts** in PRD v0.3–this §5 (class names and documented `data-*` attributes) · generated filenames (`assets/…` paths documented as stable). **Not covered:** the Python import API (only `md2site.__version__` and `md2site.cli.main`), cache/baseline file formats, CSS/JS internals, experimental items (widgets, `--jobs`, CSP interplay), vendored library versions. Deprecations keep working for ≥ 2 minor releases and emit `MD2S031`. If Jay prefers **not** to promise stability, release `0.6.0` with the same code and documentation minus §7.

## 8. Budgets
| Item | Target |
|---|---|
| code annotations, 5,000-line block | ≤ 150 ms; per-block caps: 5,000 marked lines, 99 notes |
| Mermaid directive parsing, 10,000 `click` lines | ≤ 100 ms |
| design-system page build, 500 custom properties | ≤ 500 ms; `check` contrast lint on default theme ≤ 30 ms |
| widget srcdoc build | ≤ 5 ms each; page with 20 widgets adds ≤ 3 MB HTML at the 128 KB cap and loads lazily |
| widget bridge | message validation ≤ 0.2 ms; flood of 1,000 msgs/s keeps the host UI responsive (no long task > 100 ms) |
| `components.js` / widgets host script | widgets host ≤ 8 KB, loaded only on pages with widgets; SDK ≤ 4 KB |
All new stress cases satisfy the headroom rule (≥ 20 %).

## 9. Non-goals (final)
Slide-deck mode · annotation/feedback overlay · quiz and reply-assembler blocks · bundle/collections/feed · widget network access of any kind · widgets sharing state with each other or the page · executing widget code at build time · Mermaid `securityLevel` changes · code execution (run-this-snippet) features · theme editors. These are written into `docs/roadmap.md` as "not planned".

## 10. Success criteria
1. Manifests `code_annotations`, `mermaid_click`, `design_system`, `widgets` all PASS, plus every earlier manifest.
2. Widget adversarial suite (≥ 60 attempts across storage, network, navigation, messaging, DoS) is green on Chromium, Firefox and WebKit; the local canary server receives **zero** requests from widgets.
3. Zero-cost: all earlier fixtures/corpora byte-identical to 0.5.0 except listed CSS/JS changes.
4. axe: zero serious/critical on a page with annotated code (all marker kinds), an interactive Mermaid page, the design-system page (both themes) and a widget page; contrast tests green.
5. Contract goldens exist for every stable markup contract; schemas published for config and JSON outputs; deprecation plumbing tested.
6. A maintainer can follow `docs/maintaining.md` from a fresh clone to run every suite and cut a release without outside help (verified by actually doing it in Prompt 61).
