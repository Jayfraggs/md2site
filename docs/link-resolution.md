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
| `[x](dir/)` | Directory with `index.md` / `README.md` | `dir/index.html` (never a bare directory) |
| `[[Note]]`, `[[Note#H]]`, `[[Note\|Label]]`, `[[folder/Note]]` | Page | Relative HTML link via path → stem → title → alias |
| `![[img.png]]`, `![](./img.png)` | Asset in docs | Copied to mirrored path, relative URL |
| `[x](../src/server.py#L42)` | File outside docs, inside `repo_root` | Rewritten according to `source_link_mode` |
| `![](../assets/logo.png)` | Image outside docs | Copied to `_site/_external/<repo-relative path>` |
| `http(s)://`, `mailto:`, `tel:` | External | Untouched; `http(s)://` gains `class="external"` and `rel="noopener"` |
| `#anchor` | Same page | Validated against heading IDs |
| `/abs/path` | Root-relative | Treated as relative to `docs_dir` |

## Source-File Link Modes

| Mode | Example output for `../src/md2site/links.py#L42` | Notes |
|---|---|---|
| `relative` | `../../src/md2site/links.py#L42` | Works via `file://` while `_site/` stays inside the repo checkout |
| `editor` | `vscode://file/<abs-path>:42` | Supports `vscode`, `vscode-insiders`, `cursor` |
| `remote` | `https://github.com/Jayfraggs/md2site/blob/main/src/md2site/links.py#L42` | Requires `remote_repo_url` (falls back to `relative` + `MD2S010`) |
| `auto` | `href` = relative + `data-remote` = remote | Uses relative on `file://` and `localhost`, swaps to remote elsewhere |

> [!NOTE]
> When `--out` / `output_dir` is placed outside `repo_root` under `relative` or `auto` mode, same-mount builds compute working relative paths on that filesystem. For portable hosting across machines—or cross-drive Windows paths (which fall back to `remote_repo_url` if set, otherwise `file:///` with diagnostic `MD2S011`)—pass `--mode remote` or `--mode editor`.

## Diagnostics Codes

Implemented in [`diagnostics.py`](../src/md2site/diagnostics.py):

| Code | Meaning |
|---|---|
| `MD2S001` | Broken Markdown link (target `.md` not found) |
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
