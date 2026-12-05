---
title: Quickstart
order: 1
---

# Quickstart

## Zero-Config Build

Any directory of `.md` files builds with zero configuration:

```bash
md2site build docs
```

Open `docs/_site/index.html` directly in your browser via `file://`.

## Initialize Config & `.gitignore`

To create `md2site.config.json`, a `custom.css` stub, and add `docs/_site/` to your repository `.gitignore`:

```bash
md2site init docs
md2site build docs --strict
```

## Validate Links Without Writing

Run `md2site check` to validate every Markdown link, `#anchor`, `[[wikilink]]`, asset, and repository file reference:

```bash
md2site check docs --json
```

Exit codes follow [the CLI contract](./cli.md#exit-codes): `0` when clean, `1` when diagnostics exist under `check` or `build --strict`, and `2` on config or I/O errors.

## Live Preview While Editing

```bash
md2site watch docs --open
```

`md2site watch` serves `_site/` on `127.0.0.1:8000` (auto-retrying subsequent ports if busy), watches for edits with a 150 ms debounce, and reloads open browser tabs over Server-Sent Events (implemented in [`server.py`](../src/md2site/server.py) and [`watcher.py`](../src/md2site/watcher.py)).
