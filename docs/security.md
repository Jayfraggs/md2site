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
