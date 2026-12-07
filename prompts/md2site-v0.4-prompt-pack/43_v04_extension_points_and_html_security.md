# Prompt 43 — Extension points (no plugin system) and HTML security

**Goal:** give users escape hatches without a plugin API, and make md2site safe to run on **untrusted** Markdown (agent-written docs, community vaults): an HTML sanitizer with an XSS test suite, plus an optional Content-Security-Policy.
**Depends on:** 32 (attribute allowlist), 35, 38. **Read first:** `AGENTS.md`, `00_V04_CONTEXT.md`, `PRD_v0.4_delta.md` §3 (`html_policy`, extension points, `csp`), §4 (`MD2S021`), §6 (row 43); `markdown.py` (raw HTML handling), `templates/base.html`.
**Modules you own:** new `sanitize.py`, `markdown.py` (policy hook), `render.py`/`templates/` (extension points, CSP), `assets.py` (extra css/js), `config.py`, `diagnostics_catalog.py`.
**Time box:** ~3.5 h. CSP is COULD — do it last and drop it if the `file://` matrix doesn't work.

## Part A — `html_policy`
1. **Policies:** `allow` (default; today's behaviour — `allow_html: true` is an alias), `escape` (all raw HTML shown as text; alias for `allow_html: false`), `sanitize` (new).
2. **`sanitize` — allowlist, never denylist.** Parse raw `html_block`/`html_inline` with `html.parser` under size/nesting caps (fail closed: unparseable fragments are escaped). Allowed elements: `a abbr b bdi bdo blockquote br caption cite code col colgroup dd del details dfn div dl dt em figcaption figure h1–h6 hr i img ins kbd li mark ol p pre q rp rt ruby s samp small span strong sub summary sup table tbody td tfoot th thead time tr u ul var wbr`. Allowed attributes per element (global: `id class title lang dir`; `a`: `href` (http/https/mailto/tel/relative/`#`), `rel`, `target`; `img`: `src` (relative, `data:image/png|jpeg|gif|webp` only, or https), `alt width height loading`; `td/th`: `colspan rowspan scope`; `time`: `datetime`; `details`: `open`). Always dropped: `script style iframe object embed applet frame frameset form input button select textarea link meta base svg math audio video source track canvas template slot noscript`, every `on*` attribute, `style`, `srcdoc`, `formaction`, `javascript:`/`vbscript:`/`data:` (non-image) URLs including entity/whitespace/case obfuscation, `xlink:href`, and namespaced attributes. `target="_blank"` forces `rel="noopener noreferrer"`. Dropped elements/attributes emit one `MD2S021` **info** per page with counts and first line (never silent). Text content of dropped elements is kept as text (except `script`/`style`, whose content is discarded).
3. **Interaction with other features:** MDX/JSX placeholders, callouts, tabs, math, Mermaid and attribute lists emit **trusted** markup (not re-sanitized); user-supplied values inside them (labels, titles, props, class names) stay escaped/validated as before. Sanitization applies to *Markdown-authored raw HTML only*. Document the trust boundary precisely in `docs/security.md`.
4. **XSS suite:** write ≥ **80 vectors** yourself (do not paste an external list verbatim; cover the families in the OWASP XSS evasion cheat-sheet from your own knowledge): script variants, event handlers, malformed tags, unclosed attributes, entity/Unicode/null-byte obfuscation, mixed-case tags, `<svg onload>`, `<math>` namespaces, `<a href="jav&#x09;ascript:…">`, `<img src=x onerror>`, `srcdoc`, `<base>`, `<meta refresh>`, CSS `expression()`/`url(javascript:)` in `style`, `<form action>`, `<iframe src=data:…>`, mutation-XSS shapes (`<noscript><p title="</noscript><img src onerror=…>">`), comment/CDATA tricks, nested/overlapping tags, huge attribute values. Each asserts the sanitized output, parsed with `html.parser`, contains **no** disallowed element, **no** `on*`/`style` attribute and **no** executable URL. Hypothesis generates random tag-soup (tags × attributes × quoting styles × entities) with the same invariant (property 5 of Prompt 21 extended).
5. **Browser proof (Prompt 30 suite):** a page built from the vector corpus with `sanitize` executes **no** script (install a `window.__xss` sentinel via init script; assert it stays unset and no dialogs fired) in Chromium/Firefox/WebKit.

## Part B — extension points (opt-in, documented as the user's responsibility)
6. `head_html`, `body_end_html`: inline strings or `@path/to/file.html` (read at build time, relative to the config file). `extra_css`/`extra_js`: lists of files copied to `assets/extra/` and linked after `custom.css` / before `</body>` (classic scripts, `defer`); URLs (`http(s)://`) are rejected unless `extension_allow_remote: true`, in which case a **warning** states the offline principle no longer holds. `templates_dir`: Jinja templates with the same relative names override built-ins (`partials/footer.html`, `partials/header.html`, `page.html`, …); the loader validates required blocks/macros, uses `StrictUndefined`, and `md2site check` reports a clear error naming the missing block. Overrides are hashed into the cache fingerprint (Prompt 38).
7. **Never executes user code at build time** (no Python hooks). Document "why no plugins" and the three supported alternatives (`templates_dir`, extra assets, a post-build script in your CI).

## Part C — CSP (COULD)
8. `csp: true` emits `<meta http-equiv="Content-Security-Policy" …>` with `default-src 'none'`, `script-src` allowing only **sha256 hashes of md2site's own inline scripts** plus the files in `assets/`, `style-src` hashes for the inline theme `<style>`, `img-src` (`data:`, `https:` as configured), `font-src 'none'`, `base-uri 'none'`, `form-action 'none'`, `connect-src 'none'`. Compute hashes at render time (deterministic). **Test the `file://` matrix in Chromium, Firefox and WebKit first** — `'self'` semantics differ for `file:` origins; if no policy works on `file://`, emit CSP only when `site_url` is set (hosted) and document it. Fail closed in tests: with CSP on, the full browser suite (search, tabs, math, lightbox, nav) must still pass; with the XSS corpus, nothing executes **even with `html_policy: allow`**.

## Tests
- Sanitizer unit matrix (allowed/dropped per element and attribute, URL schemes with obfuscation, `target`/`rel` rewriting, text retention rules, nesting/size caps, fail-closed behaviour), the 80-vector suite, Hypothesis tag-soup property, trusted-markup non-interference (callouts/tabs/math/MDX placeholders unchanged under `sanitize`).
- Extension points: file vs string, relative paths, missing file error, remote rejection, ordering in `<head>`/`<body>`, template override validation, cache fingerprint invalidation, deterministic output.
- CSP (if shipped): hash correctness, browser matrix, suite-under-CSP.
- **Stress/linearity:** register the sanitizer scanner in `test_redos.py` (`<a ` ×200k unclosed, `<<<<`×1M, 5 MB attribute, 10,000-deep nesting, entity floods); `sanitize_5mb` budget; Hypothesis escaping property for `head_html`-free sites unchanged.

## Acceptance criteria
- [ ] 80-vector XSS suite + Hypothesis property green; browser sentinel never fires on 3 engines.
- [ ] Every dropped construct is reported as `MD2S021` (counts verified); no silent drops.
- [ ] `allow` and `escape` outputs byte-identical to v0.3 for existing fixtures.
- [ ] Extension points documented with the offline-principle warning; template override validation works.
- [ ] CSP either passes the 3-engine matrix on `file://` or is limited to hosted mode with the evidence recorded.
- [ ] `ruff` + tests + stress quick + browser green; `md2site build docs --strict` clean.

## Out of scope
A plugin system, Python hooks, remote includes, SVG sanitization (SVG stays disallowed under `sanitize`), subresource integrity for CDN assets.

## Commit / handoff
`feat(security): html_policy sanitize with xss suite`, `feat(site): extension points`, `feat(security): csp meta (if shipped)` → push → report (vector count, browser results, CSP decision).
