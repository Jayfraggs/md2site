# Widget Threat Model

**Status:** Experimental (Prompt 58). This threat model governs sandboxed `widget` fenced code blocks (`md2site/widgets.py`, `static/js/widget-sdk.js`, `static/js/widgets.js`). It is written before implementation and must match the runtime controls byte-for-byte.

## Assets

- **Reader's browser session:** authenticated cookies, `localStorage`/`sessionStorage`, clipboard contents, and downloaded files on the reader's machine.
- **Data in other tabs and origins:** anything reachable from the same origin or via cross-origin network requests.
- **Host site DOM:** the surrounding documentation page, navigation, theme toggle, search index, and export controls.
- **Build machine:** source files outside `docs/`, environment secrets, and build determinism.

## Actors

1. **Well-meaning author or agent** whose widget has a bug (infinite resize loop, oversized export, malformed state, stray API call).
2. **Malicious author** who embeds hostile HTML, CSS, JavaScript, or forged `postMessage` payloads inside a widget fence.
3. **Reader** who views or pastes a hostile widget into a local documentation repo.

## Capabilities We Must Deny

- Read or modify the parent document DOM, `window.parent.location`, or global variables.
- Read or write host cookies, `localStorage`, `sessionStorage`, or IndexedDB directly.
- Make any network request (`fetch`, `XMLHttpRequest`, `WebSocket`, `EventSource`, `sendBeacon`, remote `<img>`/`<script>`/`<link>`/`@font-face`).
- Navigate the top window (`top.location`, `<a target="_top">`, `<meta http-equiv="refresh">`).
- Open popups or modal dialogs (`window.open`, `alert`, `confirm`, `prompt`).
- Submit forms to external or internal targets (unless the author explicitly sets `permissions=forms`, which still hits `form-action 'none'` in CSP).
- Trigger automatic file downloads or unprompted clipboard reads/writes.
- Access powerful browser features (camera, microphone, geolocation, clipboard, fullscreen, payment, USB).
- Spoof protocol messages for another widget or another origin.
- Exhaust the host event loop or DOM with message floods or oversized payloads.

## What We Cannot Prevent

- **CPU/memory burn inside the iframe:** a tight `while (true) {}` or large allocation inside a widget's opaque origin can stall that frame or tab process. Mitigated with `loading="lazy"` and a visible **Reload widget** control.
- **Visual deception inside the widget rectangle:** a widget controls the pixels inside its own bordered `<iframe class="widget-frame">`. Mitigated by rendering a visible `<figcaption class="widget-title">`, a host-owned toolbar outside the iframe, and a collapsible `<details class="widget-source">` showing the exact source code.

## Defense Mechanisms

| Layer | Mechanism | Enforcement |
|---|---|---|
| **Build-time validation** | Fence info-string parser (≤ 2 KB, strict allowlist), `src` traversal/symlink check confined to `repo_root` and `max_source_kb`, whole-document rejection, `max_per_page` cap (20) | One `MD2S029` per invalid fence; invalid fences render as ordinary highlighted code blocks |
| **HTML escaping** | `html.escape(..., quote=True)` on the entire `srcdoc` attribute and on `title` | Prevents attribute breakout (`"`, `&`, `<`, `</iframe>`) |
| **Iframe sandbox** | `sandbox="allow-scripts"` (plus `allow-forms` only when `permissions=forms`) | **Never** includes `allow-same-origin`, `allow-popups`, `allow-top-navigation*`, `allow-modals`, or `allow-downloads` |
| **Inner CSP meta** | `default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:; connect-src 'none'; frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'` | Blocks network, nested frames, plugins, `<base>` hijacking, and form actions |
| **Permissions policy** | `allow="camera 'none'; microphone 'none'; geolocation 'none'; clipboard-read 'none'; clipboard-write 'none'; fullscreen 'none'; payment 'none'; usb 'none'"` | Denies powerful features |
| **Referrer isolation** | `referrerpolicy="no-referrer"` | Prevents referrer leakage |
| **Host bridge validation** | Checks `event.source === frame.contentWindow`, `event.origin === "null"`, `data.__md2site === 1`, matching `data.id`, allowlisted `type`, strict payload schema (types, bounds, JSON depth ≤ 8, no `__proto__`/`constructor`/`prototype` keys) | Ignores invalid messages; disables bridge after 50 violations with a visible notice |
| **Rate & size caps** | Token bucket 20 msg/s (burst 40); state ≤ `state_max_kb` (32 KB); export ≤ `export_max_kb` (256 KB); filename sanitised to `[A-Za-z0-9._-]{1,64}`; MIME allowlist (`text/plain`, `text/markdown`, `application/json`, `text/csv`) | Protects host responsiveness and storage |
| **Host-owned exports** | **Copy** and **Download** buttons live in the host document toolbar and are disabled until the widget stages an export | Clipboard write and Blob download only execute on a real user gesture in the host |
| **Site policy & CSP** | `widgets.enabled: "auto"` disables widgets whenever `html_policy` is `sanitize` or `escape`; when site `csp: true`, widgets are disabled with `MD2S030` | Fail-closed default for strict sites |

## Residual Risks

| Risk | Likelihood | Impact | Verdict |
|---|---|---|---|
| CPU/memory exhaustion inside widget frame | Medium | Medium | **Accepted with mitigation** (`loading="lazy"`, Reload control, `max_per_page=20`) |
| Misleading UI inside the iframe rectangle | Low | Low–Medium | **Accepted with mitigation** (visible frame border, host title, host toolbar, inspectable Source) |
| Browser engine quirk in `srcdoc` CSP inheritance under `csp: true` | Low | High | **Eliminated** (widgets disabled when `csp: true` until tested across all 3 engines) |
| Prototype pollution via state JSON | Low | High | **Mitigated** (recursive key blocklist + depth cap + `JSON.parse` validation on host) |
| Host storage quota exhaustion (`localStorage`) | Low | Low | **Mitigated** (per-widget `state_max_kb` cap + silent degradation on quota/private-mode errors) |
| Widget self-frame navigation (`<meta http-equiv="refresh">`, `location.assign`) | Low | Low | **Accepted with mitigation** (verified across Chromium/Firefox/WebKit: `sandbox="allow-scripts"` permits the iframe to navigate *itself*, never `top`, and cannot read host DOM/cookies/storage to exfiltrate; build emits `MD2S030` lint hint) |
| Widget fails to start or hangs before handshake | Medium | Low | **Mitigated** (5 s watchdog shows "Widget did not start" with Reload button) |

## Maintenance Review Checklist

When changing `widgets.py`, `widget-sdk.js`, `widgets.js`, or `config.py`:

1. Verify `allow-same-origin`, `allow-popups`, `allow-top-navigation`, `allow-modals`, and `allow-downloads` never appear in any `sandbox` attribute.
2. Verify the inner CSP meta string matches PRD §5 byte-for-byte.
3. Verify no network API (`fetch`, `XMLHttpRequest`, `WebSocket`) or storage API is added to `widget-sdk.js`.
4. Verify all new `postMessage` types have explicit schema validation, size bounds, and violation counting in `widgets.js`.
5. Keep `docs/widgets.md` and this document aligned with code.
