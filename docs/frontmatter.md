---
title: Front Matter
order: 4
---

# Front Matter

`md2site` supports leading **YAML** (`--- ... ---`, optional `...` closer) and **TOML** (`+++ ... +++` via stdlib `tomllib`) front matter bounded by `max_front_matter_bytes` (`262144` default).

## YAML Subset (`frontmatter.parser: "builtin"`)

The zero-dependency built-in YAML subset parser in [`frontmatter.py`](../src/md2site/frontmatter.py) runs in linear time and supports:

- **Scalar types:** strings (plain, single-quoted with `''` escapes, double-quoted with `\n`, `\t`, `\"`, `\/`, `\\`, `\0`, `\ `, `\xXX`, `\uXXXX`, `\UXXXXXXXX`, and `\<newline>` continuations), `true`/`false` booleans, integers, floats, `null`/`~`, and ISO-8601 dates kept as ISO strings.
- **Comments:** full-line `#` comments and trailing ` # ...` comments outside quotes and URL fragments.
- **Multi-line & block scalars:** literal (`|`, `|-`, `|+`), folded (`>`, `>-`, `>+`), explicit indentation digits (`|2`, `>2-`), multi-line plain scalars, and multi-line flow collections (`[ ... ]` and `{ ... }`).
- **Nested structures:** arbitrary-depth block mappings, block sequences (`- item`), block sequences of mappings, and nested flow lists/maps.
- **Diagnostics (`MD2S009`):** duplicate keys emit [`MD2S009`](./diagnostics.md#md2s009) using last-wins semantics while preserving the rest of the page's metadata; unsupported YAML anchors (`&x`), aliases (`*x`), tags (`!!x`), merge keys (`<<`), complex keys (`? `), and tab indentation emit explicit line-numbered `MD2S009` errors.

## Optional PyYAML Parser (`frontmatter.parser: "auto"`)

Install the optional extra if your documentation uses full YAML 1.1 features such as anchors/aliases or merge keys:

```bash
pip install "md2site-cli[yaml]"
```

Set `"frontmatter": { "parser": "auto" }` in `md2site.config.json`. When `pyyaml` is importable, `md2site` calls `yaml.safe_load` and normalizes parsed dates and keys cleanly; otherwise it falls back to `"builtin"`.

## Supported Fields

| Field | Behavior |
|---|---|
| `title` | Overrides page `<title>`, `<h1>` fallback, and navigation label |
| `description` | Populates `<meta name="description">` and `og:description` |
| `lang` | Overrides `<html lang>` (and automatic RTL `dir="rtl"`) |
| `order` | Numeric navigation sort key (`float` or `int`) |
| `hidden` | Omits page from sidebar nav (page still builds & searches) |
| `draft` | Excludes page unless built with `--drafts` |
| `noindex` | Emits `<meta name="robots" content="noindex">` and omits from `sitemap.xml` |
| `llms` | Set `false` to exclude page from `llms.txt` / `llms-full.txt` |
| `aliases` | Alternative wikilink / target names resolved to this page |
| `tags` | List of tag strings or comma-separated string (`a, b, c`) |
| `date` / `updated` | ISO string or `{ created, updated }` mapping for article date & `sitemap.xml` `<lastmod>` |
| `image` / `canonical` | Page-level social preview image and canonical URL overrides |
| Custom keys | Unknown or nested keys (such as `search` or `social`) are preserved in `Page.meta` cleanly |
