# Sandboxed Widgets

> **Stability:** `experimental` — widget syntax, SDK details, and site-CSP interplay may evolve before stabilization. For full-page interactive tools, prefer [HTML artifacts](configuration.md).

Sandboxed widgets let you embed small interactive mini-apps directly inside a Markdown page using a `widget` fenced code block. Each widget executes inside an opaque-origin `<iframe class="widget-frame" sandbox="allow-scripts">` with a strict CSP (`default-src 'none'; connect-src 'none'`), feature-policy denials, and a host-validated `postMessage` bridge.

See the [Widget Threat Model](threat-model.md) for assets, capabilities denied, defense mechanisms, and residual risks.

## Widgets vs HTML Artifacts

| Need | Use |
|---|---|
| Small interactive control inside a Markdown doc (≤ 128 KB fragment) | `widget` fence (`md2site new widget-page PATH`) |
| Theme-synced state persistence & host-owned Copy/Download toolbar | `widget` fence (`state=true export=markdown`) |
| Full standalone HTML document (`<!doctype html>`, custom layout/libraries) | HTML artifact (`md2site new html-artifact PATH`) |
| Site with strict `csp: true` or `html_policy: "sanitize"`/`"escape"` | HTML artifact or static Markdown (widgets auto-disable with `MD2S030`) |

## Hello Widget

```widget title="Hello widget" height=120
<p id="msg">Waiting for host handshake…</p>
<script>
md2site.ready(function (ctx) {
  document.getElementById("msg").textContent =
    "Connected! Theme mode: " + ctx.theme.mode;
});
</script>
```

## Slider With Export

This example persists state across reloads (`state=true`) and stages a Markdown snippet for the host toolbar's **Copy result** / **Download** buttons:

```widget title="Rate-limit tuner" height=160 state=true export=markdown
<label>Requests / sec: <input id="rps" type="range" min="1" max="100" value="25"></label>
<output id="out">25</output>
<script>
md2site.ready(function (ctx) {
  var rps = document.getElementById("rps");
  var out = document.getElementById("out");
  function update(val) {
    out.textContent = val;
    md2site.export({
      text: "rate_limit_rps: " + val + "\n",
      filename: "rate-limit.md",
      mime: "text/markdown"
    });
  }
  if (ctx.state && ctx.state.rps) rps.value = ctx.state.rps;
  update(rps.value);
  rps.addEventListener("input", function () {
    update(rps.value);
    md2site.setState({ rps: rps.value });
    md2site.announce("Rate limit set to " + rps.value + " requests per second");
  });
});
</script>
```

## Fence Parameters

````markdown
```widget title="My widget" height=240 state=false export=none id=my-id
<p>HTML fragment only (no <!doctype>, <html>, <head>, or <body>).</p>
```
````

| Parameter | Default | Validation |
|---|---|---|
| `title` | `"Widget"` | Displayed in `<figcaption>` and iframe `title`; HTML-escaped; ≤ 200 chars |
| `height` | `240` | Integer in `[widgets.height_min, widgets.height_max]` (`120`–`1200`) |
| `state` | `false` | `true` or `false`; persists state in host `localStorage` |
| `export` | `none` | `none`, `text`, `markdown`, `json`, or `csv` |
| `permissions` | *(empty)* | Subset of `{forms}` (adds `allow-forms`; `form-action 'none'` still applies in CSP) |
| `src` | *(inline)* | Docs-relative path inside `repo_root`, no symlinks, ≤ `widgets.max_source_kb` |
| `id` | auto (`w-<8hex>`) | `[a-z0-9-]{1,40}`, unique per page |

Invalid fences emit **one `MD2S029` warning** listing all problems and fall back to a plain code block. Whole-document bodies (`<!doctype>`, `<html>`, `<head>`, `<body>`) are rejected.

## SDK Reference (`window.md2site`)

The frozen SDK is embedded into `<head>` before author code (`≤ 4 KB`, no network, no storage):

- `md2site.ready(cb)` — called once after host `init` with `{ state, theme }`.
- `md2site.getState()` — returns the latest known state value.
- `md2site.setState(obj)` — persists state via host (debounced 250 ms).
- `md2site.resize(px | "auto")` — requests a height change (clamped by host); `"auto"` observes `document.documentElement` with `ResizeObserver`.
- `md2site.export({ text, filename?, mime? })` — stages an export payload for the host toolbar's **Copy result** / **Download** buttons.
- `md2site.announce(text, politeness?)` — writes `textContent` to a host `aria-live` region (`"polite"` or `"assertive"`).
- `md2site.theme` — current `{ mode, vars }` object mirrored from host CSS variables.
- `md2site.onTheme(cb)` — invoked whenever the host theme toggles.

## Protocol v1

All messages use the envelope `{"__md2site": 1, "id": "w-…", "type": "…", "payload": {…}}`.

| Direction | `type` | Payload | Notes |
|---|---|---|---|
| Widget → Host | `hello` | `{}` | Sent on load to request `init` |
| Widget → Host | `ready` | `{}` | Sent after SDK receives `init` |
| Widget → Host | `resize` | `{ height: number }` | Clamped to `[height_min, height_max]` |
| Widget → Host | `setState` | `{ state: json }` | Depth ≤ 8, no `__proto__`/`constructor`/`prototype`, ≤ `state_max_kb` |
| Widget → Host | `export` | `{ text, filename?, mime? }` | ≤ `export_max_kb`; MIME allowlisted; filename sanitized to `[A-Za-z0-9._-]{1,64}` |
| Widget → Host | `announce` | `{ text, politeness? }` | ≤ 500 chars; rendered via `textContent` |
| Host → Widget | `init` | `{ state, theme: { mode, vars } }` | Sent in response to `hello` |
| Host → Widget | `theme` | `{ mode, vars }` | Sent on `md2site:themechange` |
| Host → Widget | `state` | `{ state: null }` | Sent after clicking **Reset** |

The host accepts messages only when `event.source === frame.contentWindow` and `event.origin === "null"`. Messages are rate-limited (20 msg/s, burst 40). After 50 violations, the bridge disables itself with a visible notice.

## Limits & Policy

| Config key | Default | Notes |
|---|---|---|
| `widgets.enabled` | `"auto"` | Enabled unless `html_policy` is `sanitize`/`escape` or `csp: true` |
| `widgets.max_per_page` | `20` | Extras become code blocks + one `MD2S030` |
| `widgets.max_source_kb` | `128` | Max inline or `src` body size |
| `widgets.state_max_kb` | `32` | Max serialized JSON state |
| `widgets.export_max_kb` | `256` | Max staged export text |
| `widgets.height_min` / `height_max` | `120` / `1200` | Allowed & clamped iframe heights |

When site-level `csp: true` is active, widgets are disabled with `MD2S030` and rendered as code blocks.

## What Does Not Work (and Why)

- **`localStorage` / `sessionStorage` / cookies:** blocked by the opaque origin (`sandbox` omits `allow-same-origin`). Use `md2site.setState()` instead.
- **`fetch` / `XMLHttpRequest` / remote scripts & images:** blocked by inner CSP (`default-src 'none'; connect-src 'none'`).
- **Popups / `alert` / `confirm` / automatic downloads:** blocked by `sandbox`. Use `md2site.export()` so the reader initiates Copy/Download from the host toolbar.

## Accessibility Guidance

- Label every form control (`<label for="…">`) and keep interactive controls keyboard-operable.
- Use `md2site.announce()` for dynamic status updates that screen readers should hear.
- Ensure sufficient contrast in both light and dark modes using the mirrored CSS variables (`--text-primary`, `--bg-surface`, `--border-color`, `--accent`).
