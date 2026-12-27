# v0.5 fixtures

Six regression corpora (Markdown/HTML + `expected.json`), same manifest format as v0.4 plus one new case type:

| New | Meaning |
|---|---|
| case type `search_index` | `{contains: [...], not_contains: [...]}` — substrings that must / must not appear anywhere in the emitted `assets/search-index.js` (or the meta shard) |

(All v0.4 additions — `nav_order`, `diagnostics.absent`, `.mdx` mapping — are included in this folder's `run_manifest.py`.)

| Fixture | Config under test | Features (registry names) |
|---|---|---|
| `components_basic` | defaults | `badges`, `tldr` (45) · `steps`, `compare`, `timeline` (47) · `cards` (52) · `components` (umbrella, last) |
| `page_header` | `copy_markdown: true` and a default-off group | `page_header`, `source_chips`, `prompt_panel`, `copy_markdown` (46) |
| `interactive` | `glossary: "glossary.md"` | `sortable_tables`, `interactive_checklists`, `abbr`, `glossary` (48) |
| `charts` | defaults | `charts`, `stats` (49) |
| `svg_safe` | `html_policy: sanitize` | `safe_svg`, `svg_figure` (50) |
| `html_artifacts` | `artifacts.paths: ["artifacts/**"]` | `artifact_pages`, `artifact_search`, `artifact_links`, `artifact_embed` (51) · `gallery` (52) |

Starting baseline against shipped **0.4.0** (`python fixtures/run_manifest.py fixtures/<name>`): `components_basic` 0/11 · `page_header` 3/11 · `interactive` 1/6 · `charts` 1/4 · `svg_safe` 2/5 · `html_artifacts` 6/17. The few passes are negative checks the old behaviour already satisfies.

Install with Prompt 45 (copy each folder to `tests/fixtures/<name>/`, port the `search_index` case type into `tests/test_fixture_manifests.py`). **Never edit `expected.json` to make a test pass.**

Notes the prompts rely on: `components_basic` contains `steps_bad.md` (intentionally misused component → `MD2S025`); `page_header/missing_source.md` (intentionally missing file → `MD2S002`); `charts/charts.md` ends with an intentionally broken chart (`MD2S024`); `html_artifacts/artifacts/triage.html` contains intentionally broken links/resources and a remote stylesheet (`MD2S001/002/005/023`); `svg_safe/svg.md` contains hostile SVG on purpose.
