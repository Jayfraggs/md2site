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

## Mermaid click-through

- **How it works:** *(Added in Prompt 56.)*

## Design system

- **How it works:** *(Added in Prompt 57.)*

## Sandboxed widgets

- **How it works:** *(Added in Prompt 58–59.)*
