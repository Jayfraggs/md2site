# Roadmap

`md2site` is **feature-complete and in maintenance mode**.

## What Is Accepted

- Bug fixes with regression tests.
- Security fixes and hardening (see `SECURITY.md` and [Widget Threat Model](threat-model.md)).
- Compatibility updates for new Python, browser, and dependency versions.
- Vendored asset updates (Mermaid, KaTeX, axe-core) with SHA-256 verification in `THIRD_PARTY_LICENSES.md`.
- Documentation improvements.

## Requires Discussion First

- New Markdown syntax or container directives.
- New top-level `md2site.config.json` keys.
- New built-in components or CLI subcommands.

## Ideas, Not Committed

- Paginate/cap `render_dir_children_fallback` on giant flat directories with a root `index.md`.
- Optional SARIF export (`--sarif`) for CI code-scanning integration.
- Optional search synonym files and non-English per-language stemmers.
- Optional CycloneDX SBOM generation as a release artifact (dev tool only).
- Single-file `md2site bundle` archive, front-matter `collections`, and Atom/RSS `feed` emission (cut from v0.4).

See [Non-Goals](non-goals.md) for items explicitly out of scope.
