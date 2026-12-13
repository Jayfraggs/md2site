---
title: Adopting md2site
order: 9
---

# Adopting `md2site` on an Existing Repository

Migrating an existing Jekyll, MkDocs, Docusaurus, or mdBook site works in three read-only-first steps: **doctor → config → baseline**.

## 1. Run `md2site doctor`

`md2site doctor` analyzes a docs folder without modifying files or accessing the network, tallying skipped files, front-matter issues, foreign syntax, diagnostics by code, and evidence-backed configuration snippets (with the exact number of warnings resolved):

```bash
md2site doctor docs
md2site doctor docs --json
```

### Example: `mkdocs-material` (`docs/`)

Running `md2site doctor` against `squidfunk/mkdocs-material` (`85` pages) identifies build-time generated plugin anchors (`#config.*` under `blog/`, `plugins/`, `reference/`, and `setup/`) plus `mkdocs.yml`:

```text
md2site doctor — 85 pages built [0 errors, 73 warnings, 5 infos]
Diagnostics by code:
  - MD2S001 (warning): 1
  - MD2S005 (warning): 70
  - MD2S013 (warning): 2
  - MD2S021 (info): 5
Recommendations:
  - ignore: 20 broken anchors under 'blog/'
  - ignore: 11 broken anchors under 'plugins/'
  - ignore: 10 broken anchors under 'reference/'
  - ignore: 29 broken anchors under 'setup/'
Expected to resolve 70 warning(s) (73 -> 3 remaining).
```

Adding those four `ignore` rules (with a required `"reason"`) to `md2site.config.json` demotes build hook anchors to `level: "info"` (`suppressed: true` in JSON), while genuine broken links (`MD2S001`) and duplicate IDs (`MD2S013`) stay visible.

### Example: `jekyll` (`docs/_docs/`)

On Jekyll's documentation (`90` pages, `66` declaring `permalink`), `md2site` resolves clean permalink aliases automatically. Setting `"url_prefix": "/docs"` and ignoring out-of-tree site collections via `"link_ignore": ["/tutorials/**", "/resources/**", "docs/pages/**"]` drops warnings from `64` to `7`.

### Example: Importing `mdBook` / `MkDocs` / `Docsify` Navigation

`md2site` auto-discovers `mkdocs.yml`, `SUMMARY.md`, and `_sidebar.md` (`"nav_from": "auto"` default) so existing chapter order and labels are preserved immediately without rewriting files. Unlisted pages stay reachable under a collapsed **Other pages** group (`"nav_unlisted": "append"`), or can be kept searchable while hidden from the sidebar via `"nav_unlisted": "hide"`. See [Navigation & Importing](./navigation.md).

## 2. Targeted Suppressions

- **Config rules (`ignore`):** Match by `code` (or `"*"`), optional `file` and `target` globs, and a required `reason` (missing reasons emit `MD2S022` warning; unused rules emit `MD2S022` info):

```json
{
  "ignore": [
    {
      "code": "MD2S005",
      "file": "plugins/**",
      "target": "#config.*",
      "reason": "generated at build time"
    }
  ]
}
```

- **Inline comments:** Ignored inside fenced code blocks and inline code spans, evaluated against original file line numbers:
  - `<!-- md2site-ignore MD2S002 -->` — next Markdown block only
  - `<!-- md2site-ignore-file MD2S005 -->` — anywhere before the first heading applies to the whole file
  - `<!-- md2site-ignore-start MD2S001 MD2S005 -->` … `<!-- md2site-ignore-end -->` — bracketed region (`*` matches any code; unmatched tags emit `MD2S022`)

Suppressed diagnostics are **never hidden silently**: `--json` preserves them with `"level": "info"` and `"suppressed": true`, and `-v`/`--verbose` prints `[info]` lines in the terminal.

## 3. Incremental Adoption with a Baseline

When existing warnings remain that you want to fix gradually without blocking CI:

```bash
# 1. Record known warnings cleanly (keyed by code, file, target/hash — never line numbers)
md2site check docs --update-baseline

# 2. Enforce zero *new* regressions in CI (exits 0 while count <= baseline)
md2site check docs --baseline
md2site build docs --strict --baseline
```

Adding a new broken link fails immediately (`1 new, M baselined` with exit code `1`), whereas editing prose lines above an existing warning keeps its baseline match intact. Stale baseline entries that disappear over time surface as `MD2S022` `info` hints so you can shrink the baseline cleanly with `--update-baseline`.

## 4. Obsidian Vault Recipe

To publish an Obsidian vault offline without changing existing Markdown files, add a minimal `md2site.config.json`:

```json
{
  "obsidian": true,
  "nav_from": "none",
  "exclude": [".obsidian/**", ".trash/**", "Templates/**"],
  "ignore": [
    { "code": "MD2S016", "reason": "expected .canvas and dataview notices" }
  ]
}
```

See [Obsidian Vault Publishing](./obsidian.md) for the full syntax matrix (`![[transclusions]]`, `^blockid`, `#nested/tags`, `%%comments%%`, foldable callouts) and behavioral notes.
