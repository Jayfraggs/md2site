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
| `http(s)://`, `//cdn/x`, `mailto:`, `tel:`, `javascript:`, `data:` | External / ignored scheme | Untouched; `http(s)://` and `//` gain `class="external"` and `rel="noopener"` |
| `#anchor` | Same page | Validated case-sensitively against auto and `{#custom-id}` anchors (`#` targets top) |
| `/abs/path` | Root-relative | Treated as relative to `docs_dir` |

## Resolution Order (`link_style: "auto"`)

When `link_style` is `"auto"` (the default), local paths inside `docs_dir` are resolved using precomputed O(1) index tables in order (first match wins):

1. **Exact file:** exact `.md`/`.markdown` page or exact non-Markdown asset (such as `LICENSE`).
2. **`.html` / `.htm` alias:** output path lookup (`foo.html` → `foo.md`, `dir/index.html` → `dir/index.md` or `dir/README.md`).
3. **Trailing `/` directory:** directory index (`index.md`, else `README.md`). Missing index emits `MD2S001` (`directory has no index page`).
4. **Extensionless probe** (including dotted names like `v1.2`): `P.md` → `P.markdown` → `P/index.md` → `P/README.md`. If both `P.md` and `P/index.md` exist, `P.md` wins and `MD2S012` is emitted once per source page + target.
5. **Broken link:** page-like targets (including missing `.html`/`.htm` and extensionless paths) emit `MD2S001` with nearest page `suggestion`; asset extensions emit `MD2S002`.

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

## Custom Heading IDs & Fragments

Headings ending with `{#custom-id}` reserve their explicit ID before automatic GitHub-style slugs are assigned, ensuring later headings with matching text receive non-colliding `-1`, `-2` suffixes. Reusing an explicit `{#id}` on the same page emits `MD2S013` (first wins; later duplicates receive automatic slugs). Fragment validation (`MD2S005`) validates both automatic and custom IDs case-sensitively.

## Diagnostics Codes

Implemented in [`diagnostics.py`](../src/md2site/diagnostics.py):

| Code | Meaning |
|---|---|
| `MD2S001` | Broken Markdown link (target page not found or directory lacks index) |
| `MD2S002` | Broken file or asset link |
| `MD2S003` | Ambiguous wikilink (resolved to nearest candidate) |
| `MD2S004` | Unresolved wikilink |
| `MD2S005` | Broken `#anchor` heading fragment |
| `MD2S006` | Case mismatch (works on case-insensitive FS, fails on Linux) |
| `MD2S007` | Target escapes `repo_root` |
| `MD2S008` | Output path or asset collision |
| `MD2S009` | Malformed front matter or invalid UTF-8 bytes |
| `MD2S010` | `remote` or `auto` mode used without `remote_repo_url` |
| `MD2S011` | Cross-filesystem `relative` repo-file fallback when `--out` cannot reach `repo_root` |
| `MD2S012` | Ambiguous clean link (both `file.md` and `file/index.md` exist) |
| `MD2S013` | Duplicate explicit heading ID (`{#id}` used twice on one page) |
