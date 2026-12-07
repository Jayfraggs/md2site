---
title: Link Resolution & Diagnostics
order: 4
---

# Link Resolution & Diagnostics

Every reference in Markdown is resolved during the second pass in [`links.py`](../src/md2site/links.py) and [`wikilinks.py`](../src/md2site/wikilinks.py). Broken links are never silently dropped: they emit a structured diagnostic and stay visibly marked in HTML (`class="broken-link"`).

## Supported Reference Types

| Source syntax | Target | Output |
|---|---|---|
| `[x](./a.md#h)` | `.md` in docs | Relative `.html#h`; anchor validated |
| `[x](/guide/quick-start)`, `[x](./team)` | Clean / extensionless page (`link_style: "auto"`) | Relative `.html`; query and `#anchor` preserved |
| `[x](/guide/tooling.html#h)`, `[x](a.htm)` | `.html` / `.htm` alias to `.md` (`link_style: "auto"`) | Relative `.html#h` |
| `[x](/api/v1.2)` | Dotted filename without `.md` (`api/v1.2.md`) | Relative `api/v1.2.html` |
| `[x](dir/)` | Directory with `index.md` / `README.md` | `dir/index.html` (never a bare directory) |
| `[x](/LICENSE)` | Exact non-Markdown file in docs | Exact file wins over `.md` clean probing |
| `[[Note]]`, `[[Note#H]]`, `[[Note\|Label]]`, `[[folder/Note]]` | Page | Relative HTML link via path → stem → title → alias |
| `![[img.png]]`, `![](./img.png)` | Asset in docs | Copied to mirrored path, relative URL |
| `[x](../src/server.py#L42)` | File outside docs, inside `repo_root` | Rewritten according to `source_link_mode` |
| `![](../assets/logo.png)` | Image outside docs | Copied to `_site/_external/<repo-relative path>` |
| `http(s)://`, `//cdn/x`, `mailto:`, `tel:` | HTTP(S) / mail / phone | Untouched; `http(s)://` and `//` gain `class="external" rel="noopener"` |
| `irc://`, `ftp://`, `ssh://`, `slack://`, `sms:`, … | Any other RFC 3986 URI scheme | Preserved byte-for-byte with `data-scheme="<scheme>"` (no `MD2S001`/`MD2S002`) |
| `javascript:`, `data:`, `vbscript:` | Dangerous scheme | Neutralized cleanly |
| `?q=x`, `?q=x#frag`, `/?q=x` | Query-only / root query links | `?q=x` resolves to current page (`page.html?q=x`); `/?q=x` resolves to root `index.html?q=x` |
| `.github/ci.yml`, `.vscode/…`, `node_modules/…`, `exclude` | Files in excluded dirs inside `docs_dir` | Resolved as repo-file links via disk lookup without copying into output |
| `#anchor` | Same page | Validated case-sensitively against headings, `{#id}`, footnote IDs (`#fn1`, `#fnref1`), and raw HTML `id=`/`name=` |
| `/abs/path` | Root-relative | Treated as relative to `docs_dir` |

## Resolution Order (`link_style: "auto"`)

When `link_style` is `"auto"` (the default), local paths inside `docs_dir` are resolved using precomputed O(1) index tables in order (first match wins):

1. **Query-only / empty path:** `?q=x`, `?q=x#frag`, `#frag`, and `""` always resolve to the current source page (never falling back to directory index), while `/?q=x` resolves to docs-root `index.html`.
2. **Exact file or excluded repo file:** exact `.md`/`.markdown` page, excluded/hidden directory target (checked directly on disk without copying to `_site/`), or exact non-Markdown asset (such as `LICENSE`).
3. **`.html` / `.htm` alias:** output path lookup (`foo.html` → `foo.md`, `dir/index.html` → `dir/index.md` or `dir/README.md`).
4. **Trailing `/` directory:** directory index (`index.md`, else `README.md`). Missing index emits `MD2S001` (`directory has no index page` only when the directory actually exists).
5. **Extensionless probe** (including dotted names like `v1.2`): `P.md` → `P.markdown` → `P/index.md` → `P/README.md`. If both `P.md` and `P/index.md` exist, `P.md` wins and `MD2S012` is emitted once per source page + target.
6. **Broken link:** page-like targets (including missing `.html`/`.htm` and extensionless paths) emit `MD2S001` with nearest page `suggestion`; asset extensions emit `MD2S002`.

Set `"link_style": "strict"` in `md2site.config.json` to restrict local resolution to v0.2 rules (explicit `.md` extensions and directory paths only).

## Source-File Link Modes

| Mode | Example output for `../src/md2site/links.py#L42` | Notes |
|---|---|---|
| `relative` | `../../src/md2site/links.py#L42` | Works via `file://` while `_site/` stays inside the repo checkout |
| `editor` | `vscode://file/<abs-path>:42` | Supports `vscode`, `vscode-insiders`, `cursor` |
| `remote` | `https://github.com/Jayfraggs/md2site/blob/main/src/md2site/links.py#L42` | Requires `remote_repo_url` (falls back to `relative` + `MD2S010`) |
| `auto` | `href` = relative + `data-remote` = remote | Uses relative on `file://` and `localhost`, swaps to remote elsewhere |

> [!NOTE]
> When `--out` / `output_dir` is placed outside `repo_root` under `relative` or `auto` mode, same-mount builds compute working relative paths on that filesystem. For portable hosting across machines—or cross-drive Windows paths (which fall back to `remote_repo_url` if set, otherwise `file:///` with diagnostic `MD2S011`)—pass `--mode remote` or `--mode editor`.

## Anchors, Custom Heading IDs & Footnotes

[`AnchorIndex`](../src/md2site/links.py) indexes valid case-sensitive targets per page from four sources:

- Markdown headings and explicit `{#custom-id}` attributes (later colliding headings receive `-1`, `-2` suffixes; duplicate `{#id}` emits `MD2S013`).
- Footnote targets (`fn1`, `fnref1`, `fnref1:1`, …) emitted by Markdown footnotes.
- Raw HTML `id=` and `name=` attributes inside `html_block` / `html_inline` tokens (bounded linear scan ignoring comments, CDATA, `<script>`, `<style>`, code spans, and fenced code blocks).

Broken anchors (`MD2S005`) report candidate IDs found on that page alongside the closest suggestion. Skipped doc-like files (`.mdx`, `.rst`, `.adoc`, `.txt`) emit one `MD2S016` summary notice per extension rather than disappearing silently.

## Aliases, `url_prefix`, `link_map` & Redirects

`md2site` indexes legacy and vanity routes declared in page front matter (`permalink`, `url`, `slug`, `aliases`, `redirect_from`) via [`aliases.py`](../src/md2site/aliases.py):

- **Table precedence (first match wins):** exact non-Markdown file → exact rendered `.html` page → declared aliases in sorted nav order → directory `index.md`/`README.md` → extensionless probe. Colliding declarations emit `MD2S019`, and redirect stubs never overwrite real pages.
- **`url_prefix`:** When configured (e.g. `"/docs"`), leading-`/` site links matching `<url_prefix>/...` have the prefix stripped once on a segment boundary (both with and without the prefix are accepted).
- **`link_map`:** Prefix rewrites matched longest-prefix-first before local link checking, preserving `#anchor` and `?query` suffixes; externalized HTTP(S) targets gain `class="external" rel="noopener"`.
- **`link_ignore`:** Linear-time glob patterns matched via [`globs.py`](../src/md2site/globs.py); matching links remain untouched without `class="broken-link"` or `MD2S001`/`MD2S002`.
- **Redirect emission (`redirects.enabled`):** `"html"` writes minimal self-contained `file://`-safe `<meta http-equiv="refresh">` stubs (`noindex`, relative `url=`, fallback link, optional `<link rel="canonical">` when `site_url` is set); `"netlify"` writes sorted `301` rules to `_redirects`.

## Diagnostics Codes

Defined in [`diagnostics_catalog.py`](../src/md2site/diagnostics_catalog.py) and documented with examples and fixes in the [Diagnostics Reference](./diagnostics.md) (or via `md2site explain <CODE>`).
