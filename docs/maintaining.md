---
title: Maintaining md2site
order: 16
---

# Maintaining md2site

Subsystem notes for future maintainers: how each piece works, how to test it, sharp edges, and pinned assets.

## Code annotations (`ext_codenotes.py`)

- **How it works:** During fence rendering (`markdown.py`), code blocks with `[!code ...]` markers or `(N)` notes (when immediately followed by an ordered list) are lexed with Pygments so only trailing comment tokens on each line are inspected—keeping strings, template literals, and mid-line comments untouched. Blocks without Pygments lexers (or over `max_highlight_bytes`) use a bounded per-language comment-prefix table. Each line is wrapped in `<span class="code-line" [data-kind="..."]>`; `highlight` lines also keep `<span class="hll">`.
- **Copy semantics:** `app.js` / `components.js` build copied text from `.code-line` elements, skipping `[data-kind="remove"]` lines, stripped markers, and CSS-counter line numbers; `llms.txt` and "Copy as Markdown" payloads keep the original Markdown source with markers intact so agents see the full diff/annotation intent.
- **How to test:** `.venv/bin/pytest tests/test_codenotes.py -q` and `.venv/bin/python md2site-final-prompt-pack/fixtures/run_manifest.py tests/fixtures/code_annotations`.
- **Sharp edges:** Never switch marker detection to a full-file regex (it would corrupt string literals); blocks with neither markers nor valid note lists must stay byte-identical to 0.5.0.
- **Pinned assets:** None (pure Python + `md2site.css` + `components.js`).

## Mermaid click-through (`mermaid_ext.py`)

- **How it works:** During `parse()`, `click` directives are parsed linearly, checked for callbacks/dangerous schemes (`MD2S025`), and stripped before Mermaid sees them (`securityLevel` stays `"strict"`). Pending entries are resolved in `links.py` (`resolve_site_with_index`) with exact click line numbers and emitted as compact sorted-key `data-links` JSON. `mermaid notes` fences pair with an immediately following definition list (`data-notes` + `class="diagram-notes"`).
- **Node-id heuristic:** `extract_mermaid_nodes()` returns `dict[node_id, label]` for simple `flowchart`/`graph` diagrams (ignoring comments, keywords, pipe edge labels, and `:::class`), and `None` ("not confident") for unsupported syntax (`@{...}`, `pie`, `gantt`, etc.) so unknown-term validation skips false positives.
- **How to test:** `.venv/bin/pytest tests/test_mermaid_ext.py -q` and `.venv/bin/python md2site-final-prompt-pack/fixtures/run_manifest.py tests/fixtures/mermaid_click`.
- **Upgrading vendored Mermaid:** Re-run the `mapMermaidNode` id-mapping corpus test in `tests/test_mermaid_ext.py` against the new version's generated SVG node IDs (`flowchart-ID-0`, `state-ID-0`, `classId-ID-0`, `entity-ID-0`).
- **Pinned assets:** `mermaid.min.js` `12.3.0` (`src/md2site/static/vendor/mermaid.min.js`).

## Design system (`tokens.py`, `contrast.py`, `ext_designsystem.py`)

- **How it works:** `tokens.py` merges built-in `md2site.css` tokens, `theme.*` config, and `:root` / `[data-theme="dark"]` declarations from `custom.css` and local `extra_css` via a bounded declaration scanner (5 MB cap, `var()` resolution with cycle detection). `contrast.py` computes WCAG 2.x ratios and HSL lightness suggestions, emitting `MD2S028` per `design_system.contrast_policy`. `ext_designsystem.py` expands `::: design-system` and triggers `assets/design-tokens.{json,css}` exports.
- **Why a scanner, not a CSS engine:** Avoids adding a runtime CSS parser dependency while supporting `:root`, `[data-theme="light"]`, and `[data-theme="dark"]` reliably and linearly.
- **How to add a contrast pair:** Append a `ContrastPair(name, fg_token, bg_token, min_ratio)` to `DEFAULT_CONTRAST_PAIRS` in `src/md2site/contrast.py` (or add `{fg, bg, min}` in `design_system.pairs`).
- **How to test:** `.venv/bin/pytest tests/test_design_system.py -q` and `.venv/bin/python md2site-final-prompt-pack/fixtures/run_manifest.py tests/fixtures/design_system`.
- **Pinned assets:** None.

## Sandboxed widgets

- **How it works:** *(Added in Prompt 58–59.)*
