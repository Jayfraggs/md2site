# Fixtures

Two regression corpora, each a `docs/` tree plus an `expected.json` manifest.

| Fixture | What it protects | Used by prompts |
|---|---|---|
| `vitepress_links/` | extensionless links, `.html` links, directory links, dotted filenames, anchors, query strings, ambiguity, seeded broken links with exact line numbers; modelled on the link styles in `vuejs/docs` | 19, 20, 21 |
| `mkdocs_syntax/` | inline extras, definition lists, custom ids, `[TOC]`, code-fence meta, MkDocs admonitions, VitePress containers, tabs, math, metadata, sitemap/404/llms | 23–28 |

## Manifest format (`expected.json`)
```json
{ "name": "…", "docs": "docs",
  "groups": [ { "id": "auto", "config": { "link_style": "auto" }, "cases": [ … ] } ] }
```
Each **group** is built once from a temp copy of `docs/` with `md2site.config.json` written from `config`. Each **case** has a `type` and a `feature` (see `tests/implemented_features.txt`, Prompt 00 rule 5):

| type | Fields | Meaning |
|---|---|---|
| `diagnostics` | `expect` (list of `{code,file,line,suggestion_contains?}`), `exact`, `only_files`, `min_count`, `contains_code` | compare against `md2site check --json`; `file` is relative to the docs dir |
| `link` | `page`, `text`, `target`, `fragment?`, `query?`, `external_href?` | find the `<a>` with that visible text in the page's output, resolve its `href` relative to the page, assert it points at `target` (a file that must exist), never starts with `/`, never ends with `/` |
| `html` | `page`, `scope` (`article`\|`page`), `contains`, `not_contains`, `regex` (DOTALL), `count` | substring/regex assertions on output HTML |
| `files` | `exists`, `absent` | output-tree assertions |
| `sitemap` | `base`, `must_include`, `must_exclude` | parse `sitemap.xml`; every `<loc>` starts with `base` |

`"tier": "could"` cases report WARN instead of FAIL.

## Reference runner
`python fixtures/run_manifest.py <fixture dir> [--features tests/implemented_features.txt] [--only FEATURE…] [--verbose]` — builds with the **installed** `md2site` (`python -m md2site`). Port it to pytest in Prompt 19 (keep the manifest format unchanged). With no `--features` it runs everything, which against 0.2.0 shows the starting failures recorded in `findings/PREPACK_FINDINGS.md §5`.
