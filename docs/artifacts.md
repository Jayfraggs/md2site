# HTML Artifact Pages

`md2site` treats self-contained `.html` / `.htm` files as first-class pages: discovered, described, indexed in search, link-checked, embedded in site chrome inside a sandboxed `<iframe>`, and openable standalone.

## Selection (`artifacts.enabled`)

| Value | Behaviour |
|---|---|
| `"auto"` (default) | `.html`/`.htm` files matching `artifacts.paths` globs **or** containing `<meta name="md2site:artifact" content="true">` in the first 256 KB become artifact pages. |
| `true` | All `.html`/`.htm` files (outside `output_dir`, dot-dirs, and `_`-prefixed dirs) become artifact pages. |
| `false` | No HTML files become artifacts (plain asset behaviour). |

Plain `.html` files not selected as artifacts are reported once per build with an `MD2S027` info notice. Files exceeding `artifacts.max_bytes` (default 5 MB) or failing UTF-8 decoding fall back to plain assets with an `MD2S027` warning.

## Metadata `<meta>` Tags

- `<title>` (fallback first `<h1>`, then humanized filename)
- `<meta name="description" content="...">`
- `<meta name="md2site:tags" content="planning, editor">`
- `<meta name="md2site:order" content="1">`
- `<meta name="md2site:hidden" content="true">` / `draft` / `date` / `status` / `aliases` / `thumbnail`
- `<meta name="md2site:mode" content="embed|standalone">`
- `<meta name="md2site:trust" content="true">` (adds `allow-same-origin`; reduces isolation)
- Optional sidecar `name.html.md`: Markdown front matter + body rendered as an intro above the embedded frame.

## Embed vs Standalone & Sandbox Trade-offs

By default (`artifacts.mode: "embed"`):
- The canonical page `name.html` renders site chrome with `<iframe class="artifact-frame" sandbox="allow-scripts allow-popups allow-popups-to-escape-sandbox allow-forms allow-downloads allow-modals allow-top-navigation-by-user-activation" src="name.raw.html" allow="clipboard-write; fullscreen" loading="lazy">`.
- `name.raw.html` is copied byte-identical next to the wrapper and linked via **Open standalone**.
- **`allow-same-origin` is excluded by default**: artifact JavaScript runs in an opaque origin and cannot access `top.document`, `parent.location`, `localStorage`, `sessionStorage`, or `document.cookie` (`SecurityError`).
- **Clipboard export**: `allow="clipboard-write; fullscreen"` enables `navigator.clipboard.writeText(...)` inside the frame where the browser permits it:

```js
async function copyExport(text, btn) {
  try {
    await navigator.clipboard.writeText(text);
    btn.textContent = "Copied!";
  } catch {
    btn.textContent = "Use Open standalone to copy";
  }
}
```
