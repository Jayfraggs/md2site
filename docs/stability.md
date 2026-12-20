# Stability Policy

## Stability Promise (`{{VERSION}}`)

Covered by SemVer from the release that carries the promise: CLI commands/flags/exit codes · `md2site.config.json` keys (types, defaults, validation) · front-matter keys · diagnostic **codes and meanings** and the `check --json`/`doctor --json`/`components --json` schemas (`"version": 1`, additive-only) · Markdown extension **syntax** · the **markup contracts** (class names and documented `data-*` attributes) · generated filenames (`assets/…` paths documented as stable). **Not covered:** the Python import API (only `md2site.__version__` and `md2site.cli.main`), cache/baseline file formats, CSS/JS internals, experimental items (widgets, `--jobs`, CSP interplay), vendored library versions.

Deprecated config keys, values, and CLI flags remain functional for at least 2 minor releases and emit an MD2S031 info diagnostic naming the replacement.

## Public Python API

`md2site.__all__ = ["__version__", "main"]` (and `md2site.cli.main`). Nothing else in `src/md2site/` is a supported Python import API.

## Configuration Keys

| Key | Stability |
|---|---|
| `allow_html` | `deprecated` |
| `artifacts` | `stable` |
| `attr_allowlist` | `stable` |
| `attr_lists` | `stable` |
| `autolink_code_paths` | `stable` |
| `backlinks` | `stable` |
| `baseline` | `stable` |
| `body_end_html` | `stable` |
| `build_date` | `stable` |
| `cache` | `stable` |
| `charts` | `stable` |
| `code_notation` | `stable` |
| `copy_markdown` | `stable` |
| `copy_markdown_max_pages` | `stable` |
| `copy_prompt_in_markdown` | `stable` |
| `csp` | `experimental` |
| `description` | `stable` |
| `design_system` | `stable` |
| `docs_dir` | `stable` |
| `edit_url` | `stable` |
| `editor_scheme` | `stable` |
| `emoji` | `stable` |
| `exclude` | `stable` |
| `extension_allow_remote` | `stable` |
| `external_check` | `stable` |
| `extra_css` | `stable` |
| `extra_js` | `stable` |
| `favicon` | `stable` |
| `foreign_syntax_warnings` | `stable` |
| `frontmatter` | `stable` |
| `gallery` | `stable` |
| `git_dates` | `stable` |
| `glossary` | `stable` |
| `head_html` | `stable` |
| `html_policy` | `stable` |
| `ignore` | `stable` |
| `includes` | `stable` |
| `inline_extras` | `stable` |
| `inline_svg` | `stable` |
| `interactive_tasks` | `stable` |
| `jobs` | `experimental` |
| `lang` | `stable` |
| `lightbox` | `stable` |
| `link_ignore` | `stable` |
| `link_map` | `stable` |
| `link_style` | `stable` |
| `linkify` | `stable` |
| `llms` | `stable` |
| `math` | `stable` |
| `max_diagnostics_shown` | `stable` |
| `max_front_matter_bytes` | `stable` |
| `max_highlight_bytes` | `stable` |
| `mdx` | `experimental` |
| `mermaid` | `stable` |
| `mermaid_interactive` | `stable` |
| `nav` | `stable` |
| `nav_from` | `stable` |
| `nav_mode` | `stable` |
| `nav_sibling_limit` | `stable` |
| `nav_unlisted` | `stable` |
| `nav_window_threshold` | `stable` |
| `nojekyll` | `stable` |
| `obsidian` | `experimental` |
| `output_dir` | `stable` |
| `prompt_max_bytes` | `stable` |
| `redirects` | `stable` |
| `remote_branch` | `stable` |
| `remote_repo_url` | `stable` |
| `repo_root` | `stable` |
| `search` | `stable` |
| `site_id` | `stable` |
| `site_title` | `stable` |
| `site_url` | `stable` |
| `social_image` | `stable` |
| `source_link_mode` | `stable` |
| `tables` | `stable` |
| `tags` | `stable` |
| `templates_dir` | `stable` |
| `theme` | `stable` |
| `toc_depth` | `stable` |
| `toc_marker` | `stable` |
| `url_prefix` | `stable` |
| `widgets` | `experimental` |
| `wikilinks` | `stable` |

## Components

| Component | Stability | Since |
|---|---|---|
| `abbr` | `stable` | `0.5.0` |
| `artifact_embed` | `stable` | `0.5.0` |
| `artifact_links` | `stable` | `0.5.0` |
| `artifact_pages` | `stable` | `0.5.0` |
| `artifact_search` | `stable` | `0.5.0` |
| `badges` | `stable` | `0.5.0` |
| `cards` | `stable` | `0.5.0` |
| `charts` | `stable` | `0.5.0` |
| `code_markers` | `stable` | `0.6.0` |
| `code_notes` | `stable` | `0.6.0` |
| `compare` | `stable` | `0.5.0` |
| `components` | `stable` | `0.5.0` |
| `copy_markdown` | `stable` | `0.5.0` |
| `design_system` | `stable` | `0.6.0` |
| `gallery` | `stable` | `0.5.0` |
| `glossary` | `stable` | `0.5.0` |
| `interactive_checklists` | `stable` | `0.5.0` |
| `mermaid_links` | `stable` | `0.6.0` |
| `mermaid_notes` | `stable` | `0.6.0` |
| `page_header` | `stable` | `0.5.0` |
| `prompt_panel` | `stable` | `0.5.0` |
| `safe_svg` | `stable` | `0.5.0` |
| `sortable_tables` | `stable` | `0.5.0` |
| `source_chips` | `stable` | `0.5.0` |
| `stats` | `stable` | `0.5.0` |
| `steps` | `stable` | `0.5.0` |
| `svg_figure` | `stable` | `0.5.0` |
| `timeline` | `stable` | `0.5.0` |
| `tldr` | `stable` | `0.5.0` |
| `widgets` | `experimental` | `0.6.0` |

## CLI Commands

| Command | Stability |
|---|---|
| `md2site build` | `stable` |
| `md2site check` | `stable` |
| `md2site clean` | `stable` |
| `md2site components` | `stable` |
| `md2site config-schema` | `stable` |
| `md2site doctor` | `stable` |
| `md2site explain` | `stable` |
| `md2site fix` | `stable` |
| `md2site graph` | `stable` |
| `md2site hook` | `stable` |
| `md2site init` | `stable` |
| `md2site new` | `stable` |
| `md2site serve` | `stable` |
| `md2site tokens` | `stable` |
| `md2site watch` | `stable` |
| `md2site build --jobs` | `experimental` |

## Diagnostic Codes

| Code | Level | Stability |
|---|---|---|
| `MD2S001` | `warning` | `stable` |
| `MD2S002` | `warning` | `stable` |
| `MD2S003` | `warning` | `stable` |
| `MD2S004` | `warning` | `stable` |
| `MD2S005` | `warning` | `stable` |
| `MD2S006` | `warning` | `stable` |
| `MD2S007` | `warning` | `stable` |
| `MD2S008` | `warning` | `stable` |
| `MD2S009` | `warning` | `stable` |
| `MD2S010` | `warning` | `stable` |
| `MD2S011` | `warning` | `stable` |
| `MD2S012` | `warning` | `stable` |
| `MD2S013` | `warning` | `stable` |
| `MD2S014` | `warning` | `stable` |
| `MD2S015` | `warning` | `stable` |
| `MD2S016` | `info` | `stable` |
| `MD2S017` | `warning` | `stable` |
| `MD2S018` | `warning` | `stable` |
| `MD2S019` | `warning` | `stable` |
| `MD2S020` | `warning` | `stable` |
| `MD2S021` | `info` | `stable` |
| `MD2S022` | `info` | `stable` |
| `MD2S023` | `info` | `stable` |
| `MD2S024` | `warning` | `stable` |
| `MD2S025` | `warning` | `stable` |
| `MD2S026` | `info` | `stable` |
| `MD2S027` | `info` | `stable` |
| `MD2S028` | `info` | `stable` |
| `MD2S029` | `warning` | `stable` |
| `MD2S030` | `info` | `stable` |
| `MD2S031` | `info` | `stable` |

## Deprecations

| Surface | Old | Replacement | Since | Remove Not Before |
|---|---|---|---|---|
| `config` | `allow_html` | `html_policy` | `0.4.0` | `0.8.0` |
