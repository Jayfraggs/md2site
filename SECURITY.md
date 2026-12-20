# Security Policy

## Supported Versions

| Version | Supported |
|---|---|
| `0.5.x` / `main` | Yes |
| `< 0.5.0` | No (upgrade to the latest release) |

## Reporting a Vulnerability

Please report security issues privately via GitHub Security Advisories on this repository rather than opening a public issue. Include:

- A minimal reproduction (Markdown input and `md2site.config.json`).
- Expected vs. actual behavior and which browser/OS was used (for runtime findings).
- Whether the issue requires `html_policy: "allow"` or works under `sanitize`/`escape`.

We aim to acknowledge reports within 72 hours and ship fixes with regression tests.

## What Counts as a Security Bug in md2site

- Escaping `docs/` or `repo_root` via `src`, includes, redirects, or asset copying (path traversal / symlink escape).
- Breaking out of `html_policy: "sanitize"` or `"escape"`, inline SVG sanitization (`svgsafe.py`), or Mermaid `securityLevel: "strict"`.
- Breaking out of a sandboxed widget (`sandbox="allow-scripts"`) or HTML artifact (`artifacts.mode: "embed"`) to access the host DOM, host storage/cookies, or network.
- Bypassing `widgets.js` `postMessage` envelope validation, prototype-key filtering, rate limiting, or filename/MIME sanitization.
- Catastrophic regex backtracking (ReDoS) in build-time parsers.

## Widget Residual-Risk Summary (Experimental)

Sandboxed widgets run in opaque-origin iframes (`sandbox="allow-scripts"`, no `allow-same-origin`) with a strict inner CSP (`default-src 'none'; connect-src 'none'`). See [docs/threat-model.md](docs/threat-model.md) for the full threat model. Residual risks:

- **CPU/memory exhaustion inside a widget frame:** mitigated with `loading="lazy"` and a host **Reload widget** button; browsers cannot hard-cap per-iframe CPU inside a tab.
- **Visual deception inside the frame rectangle:** mitigated by the host-owned title, border, toolbar, and inspectable **Source** disclosure.
- **Site CSP interplay (`csp: true`):** widgets are disabled with `MD2S030` whenever site-level CSP is enabled.
- **Self-frame navigation (`<meta http-equiv="refresh">`, `location.assign`):** `sandbox="allow-scripts"` permits a widget iframe to navigate *itself* (verified on Chromium/Firefox/WebKit); top-window navigation, parent DOM, cookies, storage, and all subresource/fetch network calls remain blocked. Build-time `MD2S030` hints flag these patterns.
