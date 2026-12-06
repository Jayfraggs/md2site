---
title: CLI Reference
order: 2
---

# CLI Reference

Implemented in [`cli.py`](../src/md2site/cli.py).

## Commands

| Command | Synopsis | Purpose |
|---|---|---|
| `init` | `md2site init [PATH] [--force] [--with-skill]` | Create config, `custom.css`, `_site/`, `.gitignore` entry, and optional `SKILL.md` |
| `build` | `md2site build [PATH] [--config FILE] [--mode ...] [--out DIR] [--strict] [--json] [--quiet] [--drafts]` | Build the static HTML site into `_site/` |
| `check` | `md2site check [PATH] [--config FILE] [--strict] [--json] [--suggest-patch]` | Resolve/validate references and optionally propose unified link diffs |
| `fix` | `md2site fix [PATH] [--config FILE] [--write] [--force] [--json]` | Dry-run or apply high-confidence link fixes inside `docs_dir` cleanly |
| `explain` | `md2site explain [CODE] [--list] [--json]` | Print cause, example, and fix for any code ([Diagnostics Reference](./diagnostics.md)) |
| `graph` | `md2site graph [PATH] [--config FILE] [--orphans] [--dead-ends] [--top N] [--json] [--dot]` | Inspect page link graph counts, orphans, dead ends, JSON, and Graphviz DOT |
| `watch` | `md2site watch [PATH] [--config FILE] [--host 127.0.0.1] [--port 8000] [--open]` | Serve locally with SSE live reload and incremental rebuilds |
| `hook` | `md2site hook` | Read post-edit JSON on stdin, check + rebuild, exit `2` on diagnostics |

Pass `md2site --version` (or `python -m md2site --version`) to print the installed version. When specifying `--out` outside the repository checkout for docs that link to repo source files, prefer `--mode remote` (or `--mode editor`) if the built site will be moved to another machine or drive.

## Exit Codes

- `0`: Success (warnings allowed in `build` unless `--strict` is set; dry-run `fix` always exits `0`).
- `1`: Diagnostics present under `check` (or remaining after `fix --write`), or errors/strict diagnostics under `build`.
- `2`: Usage, configuration, unknown `explain` code, dirty working tree under `fix --write`, filesystem I/O error, or diagnostics reported by `md2site hook`.

## Streams

- Human-readable progress and diagnostics go to **stderr**. Diffs (`--suggest-patch`, `fix`) and `explain` output go to **stdout**.
- With `--json`, **stdout** contains exactly one JSON document conforming to [`check-output.schema.json`](./schema/check-output.schema.json) (`version: 1`, `summary`, `diagnostics`, optional `patches`).
