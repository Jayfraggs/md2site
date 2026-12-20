---
title: CLI Reference
order: 2
---

# CLI Reference

Implemented in [`cli.py`](../src/md2site/cli.py).

## Commands

| Command | Synopsis | Purpose |
|---|---|---|
| `init` | `md2site init [PATH] [--force] [--with-skill]` | Create config, `custom.css`, `_site/`, `.gitignore` entry, and optional `SKILL.md` + `RECIPES.md` |
| `new` | `md2site new [TYPE] [PATH] [--title T] [--prompt TEXT \| --prompt-file F] [--sources a,b] [--status S] [--owner O] [--date D] [--force] [--list] [--json]` | Scaffold a page from a [template](./templates.md) inside `docs_dir` |
| `components` | `md2site components [NAME] [--examples] [--json]` | List [components](./components.md), print examples, or inspect contracts |
| `tokens` | `md2site tokens [PATH] [--config FILE] [--format json\|css\|md] [--out FILE]` | Export effective light/dark design tokens as DTCG JSON, CSS, or Markdown |
| `build` | `md2site build [PATH] [--config FILE] [--mode ...] [--out DIR] [--strict] [--json] [--quiet] [--drafts] [-v] [--baseline [FILE]] [--no-cache] [--jobs N\|auto]` | Build the static HTML site into `_site/` |
| `clean` | `md2site clean [PATH] [--config FILE] [--out DIR] [--quiet]` | Remove built files, `.md2site-manifest.json`, and `.md2site-cache/` |
| `check` | `md2site check [PATH] [--config FILE] [--strict] [--json] [--suggest-patch] [-v] [--baseline [FILE]] [--update-baseline [FILE]] [--external [--refresh] [--allow-private]]` | Validate links/references, propose diffs, check/update a baseline, or opt in to [external link checking](./checking-links.md) |
| `fix` | `md2site fix [PATH] [--config FILE] [--write] [--force] [--json] [--external [--refresh] [--allow-private]]` | Dry-run or apply high-confidence link fixes inside `docs_dir` cleanly (with `--external`, also safe permanent-redirect fixes) |
| `explain` | `md2site explain [CODE] [--list] [--json]` | Print cause, example, and fix for any code ([Diagnostics Reference](./diagnostics.md)) |
| `doctor` | `md2site doctor [PATH] [--config FILE] [--json]` | Read-only repo inventory, foreign-syntax tally, and evidence-based config recommendations |
| `graph` | `md2site graph [PATH] [--config FILE] [--orphans] [--dead-ends] [--top N] [--json] [--dot]` | Inspect page link graph counts, orphans, dead ends, JSON, and Graphviz DOT |
| `watch` | `md2site watch [PATH] [--config FILE] [--host 127.0.0.1] [--port 8000] [--open]` | Serve locally with SSE live reload and incremental rebuilds |
| `hook` | `md2site hook` | Read post-edit JSON on stdin, check + rebuild, exit `2` on actionable diagnostics |

Pass `md2site --version` (or `python -m md2site --version`) to print the installed version. When specifying `--out` outside the repository checkout for docs that link to repo source files, prefer `--mode remote` (or `--mode editor`) if the built site will be moved to another machine or drive.

## Exit Codes

- `0`: Success (warnings allowed in `build` unless `--strict` is set; `info`-level diagnostics never trigger non-zero exits; `--update-baseline`, `doctor`, and dry-run `fix` exit `0`).
- `1`: Actionable `warning`/`error` diagnostics remain under `check`, `fix --write`, or `build --strict` (unless baselined or suppressed).
- `2`: Usage, configuration, baseline I/O or outside-repo path, unknown `explain` code, dirty working tree under `fix --write`, filesystem I/O error, or actionable diagnostics under `md2site hook`.

## Streams

- Human-readable progress and actionable diagnostics go to **stderr** (`info` diagnostics shown only with `-v`/`--verbose`). Diffs (`--suggest-patch`, `fix`), `explain`, and `doctor` output go to **stdout**.
- With `--json`, **stdout** contains exactly one JSON document conforming to [`check-output.schema.json`](./schema/check-output.schema.json) (`version: 1`, `summary` including `infos`, `diagnostics`, optional `patches`, optional `external: {checked, cached, duration_ms}` with `--external`) or [`doctor-output.schema.json`](./schema/doctor-output.schema.json) for `doctor`.
