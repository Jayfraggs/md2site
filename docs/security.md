---
title: Security & HTML Sanitization
---

# Security Model & HTML Sanitization

`md2site` handles untrusted Markdown safely when configured with `"html_policy": "sanitize"` (or `"escape"`), enforces path/symlink confinement on all build-time includes and links, and never executes user code at build time.

## Raw HTML Policies (`html_policy`)

| Value | Alias | Behavior |
| --- | --- | --- |
| `"allow"` (default) | `allow_html: true` | Passes Markdown-authored raw HTML through unchanged (for trusted repositories). |
| `"escape"` | `allow_html: false` | Escapes all Markdown-authored raw HTML as literal plain text. |
| `"sanitize"` | — | Filters Markdown-authored raw HTML through a strict allowlist and emits one `MD2S021` `info` diagnostic per page summarizing dropped constructs. |

## Sanitizer Allowlist (`html_policy: "sanitize"`)

- **Allowed elements:** `a`, `abbr`, `b`, `bdi`, `bdo`, `blockquote`, `br`, `caption`, `cite`, `code`, `col`, `colgroup`, `dd`, `del`, `details`, `dfn`, `div`, `dl`, `dt`, `em`, `figcaption`, `figure`, `h1`–`h6`, `hr`, `i`, `img`, `ins`, `kbd`, `li`, `mark`, `ol`, `p`, `pre`, `q`, `rp`, `rt`, `ruby`, `s`, `samp`, `small`, `span`, `strong`, `sub`, `summary`, `sup`, `table`, `tbody`, `td`, `tfoot`, `th`, `thead`, `time`, `tr`, `u`, `ul`, `var`, `wbr`.
- **Allowed attributes:** global (`id`, `class`, `title`, `lang`, `dir`), `a[href, rel, target]`, `img[src, alt, width, height, loading]`, `td/th[colspan, rowspan, scope]`, `time[datetime]`, `details[open]`.
- **URL validation:** `a[href]` accepts `http://`, `https://`, `mailto:`, `tel:`, relative paths, and `#fragments`. `img[src]` accepts relative paths, `https://`, and `data:image/png|jpeg|gif|webp` only (`data:image/svg+xml` and `http:` on `img` are dropped). Entity, ASCII control-character, whitespace, and percent-encoded scheme obfuscations (`javascript:`, `vbscript:`, non-image `data:`, protocol-relative `//`) are stripped.
- **`target="_blank"` hardening:** automatically enforces `rel="noopener noreferrer"`.
- **Always dropped:** active/embedded/form/namespace tags (`script`, `style`, `iframe`, `object`, `embed`, `applet`, `frame`, `frameset`, `form`, `input`, `button`, `select`, `textarea`, `link`, `meta`, `base`, `svg`, `math`, `audio`, `video`, `source`, `track`, `canvas`, `template`, `slot`, `noscript`), HTML comments/PI/declarations, every `on*` event attribute, `style`, `srcdoc`, `formaction`, and namespaced attributes (`xlink:href`, `xmlns:*`).
- **Text & fail-closed guarantees:** inner text of dropped non-rawtext elements is preserved as escaped text; `<script>` and `<style>` contents are discarded completely. Fragments exceeding `1 MB` or `256`-deep nesting fail closed by escaping as literal text.

## Trust Boundary

`html_policy: "sanitize"` applies strictly to **Markdown-authored raw HTML**. Trusted markup synthesized by `md2site` itself — callouts, content tabs (`===`), MDX-lite `<Tabs>` / `mdx-component` placeholders, TeX math wrappers, task-list checkboxes, Mermaid blocks, Obsidian transclusion headers/media embeds, and `attr_lists` — is not re-sanitized, because all user-supplied values inside those constructs (labels, titles, class names, `data-prop-*`) remain HTML-escaped or validated at their own boundary.

Site-owner extension points (`head_html`, `body_end_html`, `extra_css`, `extra_js`, `templates_dir`) are opt-in and injected verbatim under the assumption that repository configuration is owner-controlled. Enabling `extension_allow_remote: true` for external URLs opts out of `md2site`'s zero-network offline guarantee and triggers a build warning.

## Why No Plugin System?

`md2site` intentionally **never executes third-party Python code or arbitrary build hooks** during `build` or `check`. A Python plugin API widens the supply-chain and untrusted-repo threat surface, breaks deterministic build caching, and prevents auditing every HTML emission path statically.

Instead, customize sites through three bounded mechanisms:

1. **Template overrides (`templates_dir`):** Override built-in Jinja templates (`partials/header.html`, `partials/footer.html`, `page.html`, `landing.html`, `404.html`, `base.html`) validated with `StrictUndefined` and required-block checks.
2. **Extra assets & HTML slots (`extra_css`, `extra_js`, `head_html`, `body_end_html`):** Attach local stylesheets (`assets/extra/`), classic deferred scripts, or `@file.html` fragments without touching `md2site` internals.
3. **CI post-build step:** Transform emitted static HTML or JSON artifacts (`_site/`) directly in your CI pipeline after `md2site build` finishes.

## Content-Security-Policy (`csp: true`)

Setting `"csp": true` (`false` by default) emits a strict per-page `<meta http-equiv="Content-Security-Policy" content="...">` directive in `<head>` before any scripts or stylesheets:

- `default-src 'none'; img-src 'self' data:; media-src 'self'; font-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; connect-src 'none'`
- `script-src 'self'` plus exact UTF-8 SHA-256 hashes of `md2site`'s generated inline theme initializer and KaTeX macro initializer scripts (plus any explicit origins configured via `extra_js` with `extension_allow_remote: true`).
- `style-src 'self'` plus the exact UTF-8 SHA-256 hash of `md2site`'s generated inline theme CSS on standard pages. On pages containing Mermaid diagrams (`has_mermaid`), Mermaid injects dynamic `<style>` and `style="..."` SVG attributes at runtime across Chromium, Firefox, and WebKit, so `style-src` widens automatically to `'self' 'unsafe-inline'` only on those pages.

Browser testing across Chromium, Firefox, and WebKit on `file://` confirmed `'self'` loads local `./assets/*` scripts, stylesheets, and images on all three engines, SHA-256 hashes allow built-in inline scripts while blocking injected `<script>` and `on*=` payloads even under `"html_policy": "allow"`, and pages with `head_html`/`body_end_html` should link external files via `extra_js`/`extra_css` rather than inline scripts when `csp: true` is active.

## Safe Inline SVG (`svgsafe.py`)

Under `"html_policy": "sanitize"` — and unconditionally for `![alt](x.svg){ .inline }` unless `"inline_svg": {"trust": true}` — `md2site` filters `<svg>` trees through a strict allowlist:

| Category | Allowed | Dropped / Neutralized |
|---|---|---|
| **Elements** | `svg`, `g`, `path`, `rect`, `circle`, `ellipse`, `line`, `polyline`, `polygon`, `text`, `tspan`, `title`, `desc`, `defs`, `linearGradient`, `radialGradient`, `stop`, `clipPath`, `mask`, `marker`, `symbol`, `pattern`, `use` | `script`, `style`, `foreignObject`, `iframe`, `object`, `embed`, `image`, `a`, `animate*`, `set`, `switch`, `filter`, `fe*`, `font*`, `cursor`, `view` (dropped with subtree) |
| **References** | `<use href="#local-id">` / `xlink:href="#local-id"`, `url(#local-id)` in `fill`/`stroke`/`clip-path`/`mask`/`marker-*` | External URLs, `javascript:`, `data:`, `vbscript:`, `href` on non-`<use>` |
| **Attributes & CSS** | Geometry, presentation, `id`, `class`, `role`, `aria-*`, `xmlns`, `lang`, `transform`, validated `style` declarations (`var(--name)`, `currentColor`, `#hex`, `rgb()/hsl()`, lengths) | `on*` event handlers, `data-*`, `@import`, `expression()`, CSS escapes, `/*...*/`, `!important` |
| **Caps & A11y** | `<= 5,000` elements, `<= 500 KB`, nesting `<= 64`; canonical case restored (`viewBox`, `gradientUnits`, …); decorative SVGs without `<title>`/`aria-label` get `aria-hidden="true"` | Over-cap SVGs dropped with `MD2S021`; all drops reported via `MD2S021` |

## HTML Artifact Sandbox (`artifacts`)

Embedded HTML artifact pages (`artifacts.mode: "embed"`) render `name.raw.html` inside an `<iframe class="artifact-frame">` whose `sandbox` attribute **excludes `allow-same-origin` by default**. Artifact scripts execute in an opaque origin and cannot read `top.document`, `parent.location`, `localStorage`, or `document.cookie`. Opting into `artifacts.trust: true` or `<meta name="md2site:trust" content="true">` adds `allow-same-origin` and emits an `MD2S021` info notice.

## Sandboxed Widgets (Experimental)

Inline `widget` fenced code blocks run inside an opaque-origin `<iframe class="widget-frame" sandbox="allow-scripts">` with a strict inner CSP (`default-src 'none'; connect-src 'none'`), feature-policy denials, and a validated `postMessage` bridge. See [Widget Threat Model](threat-model.md) for assets, capabilities denied, defense mechanisms, and residual risks, and [Widgets](widgets.md) for authoring and SDK docs.


