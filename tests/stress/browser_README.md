# Browser Smoke Tests (`tests/stress/test_browser_smoke.py`)

Opt-in Chromium / Playwright verification over `file://` URLs — checking real browser behavior that static HTML audits cannot observe:

- Zero uncaught `console.error` or `pageerror` exceptions on initial load and navigation.
- Strict `file://` offline contract: zero `http://` or `https://` requests on `file://` pages.
- `Ctrl+K` / `Cmd+K` search modal open latency and query filtering.
- Relative CSS & image resolution at nesting depth `>= 3` (`a/b/c/leaf.html`).
- Pre-paint `data-theme` restoration across reloads.
- Mobile (`375x812`) viewport horizontal overflow check (`scrollWidth <= clientWidth`).
- Mermaid `<svg>` rendering from vendored `assets/vendor/mermaid.min.js`.

## Setup

```bash
pip install -e ".[dev,stress,browser]"
python -m playwright install chromium
pytest -m browser -v
```

When `playwright` or its Chromium binary is not installed, `pytest -m browser` skips cleanly with setup instructions.
