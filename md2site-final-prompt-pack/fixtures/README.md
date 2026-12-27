# Final-pack fixtures

Four regression corpora (Markdown + `expected.json`) using the same manifest format as before (`run_manifest.py` includes `nav_order`, `diagnostics.absent`, `.mdx` mapping and `search_index` from earlier packs).

| Fixture | Groups | Features (registry names) |
|---|---|---|
| `code_annotations` | `default` | `code_markers`, `code_notes` (55) |
| `mermaid_click` | `default` | `mermaid_links`, `mermaid_notes`, `mermaid_click_safety` (56) |
| `design_system` | `custom-theme` (accent overrides + `custom.css`), `bad-contrast` (low-contrast token, `contrast_policy: warn`) | `design_system`, `design_tokens`, `theme_contrast_lint` (57) |
| `widgets` | `enabled`, `disabled`, `sanitize-default-off` | `widgets`, `widget_escaping` (58), `widget_policy` (58) |

Baseline against `main` (0.4.0): `code_annotations` 2/7 · `mermaid_click` 1/6 · `design_system` 1/10 · `widgets` 4/12. The few passes are negative checks.

Intentional breakage inside the fixtures: `markers.md` contains an unknown marker kind (`MD2S025`); `numbered_bad.md` a note-count mismatch (`MD2S025`); `diagram.md` a broken click target (`MD2S001`) and a rejected `call` click (`MD2S025`); `notes.md` an unmatched note term (`MD2S025`); `widget_hostile.md` contains hostile HTML on purpose; `widget_bad.md` has an out-of-range height and an unknown parameter (`MD2S029`).

Install with Prompt 55 (copy each folder to `tests/fixtures/<name>/`). **Never edit `expected.json` to make a test pass.**
