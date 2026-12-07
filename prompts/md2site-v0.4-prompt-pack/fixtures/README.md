# v0.4 fixtures

Eight regression corpora (Markdown + `expected.json`). Same manifest format as the v0.3 pack, with two additions:

| New | Meaning |
|---|---|
| case type `nav_order` | `{page, labels[]}` — labels must appear in this order among the anchors of `<nav aria-label="Documentation">` on `page` |
| `diagnostics.absent` | list of `{code, file, line?}` that must **not** be present (lets one fixture check several independent features) |
| `.mdx` pages | `page: "intro.mdx"` maps to `intro.html` |

| Fixture | Features (registry names) | Protects |
|---|---|---|
| `link_edge_cases` | `link_schemes`, `query_only_links`, `link_hidden_dirs`, `html_anchors`, `link_edge_cases` | bugs B1–B4 |
| `attr_lists` | `attr_lists` | B6, safe allowlist |
| `frontmatter` | `frontmatter_yaml`, `frontmatter_toml` | B7 (+ the one genuinely invalid file must still warn) |
| `jekyll_like` | `aliases`, `url_prefix`, `redirects` | permalink/slug/redirect_from, prefix stripping, stubs |
| `mdbook_like` | `nav_summary`, `link_map`, `link_ignore`, `includes` | SUMMARY.md nav, include directives, link map/ignore |
| `mkdocs_nav` | `nav_mkdocs` | `mkdocs.yml` nav (labels, nesting, missing entry `MD2S020`) |
| `mdx_like` | `mdx`, `mdx_tabs` | B5 |
| `obsidian_vault` | `obsidian` | B8 |

Runner: `python fixtures/run_manifest.py fixtures/<name> [--features tests/implemented_features.txt] [--only FEATURE…] [-v]` (uses the installed `md2site`). Against shipped **0.3.0** the starting baseline is: `link_edge_cases` 13 pass / 6 fail · `attr_lists` 0/5 · `frontmatter` 1/9 · `jekyll_like` 0/6 · `mdbook_like` 0/6 · `mkdocs_nav` 1/2 · `mdx_like` 0/6 · `obsidian_vault` 0/6 (the few "passes" are cases the old behaviour already satisfied).

Install into the repo with Prompt 31: copy each folder to `tests/fixtures/<name>/`; port the runner additions into `tests/test_fixture_manifests.py`.
