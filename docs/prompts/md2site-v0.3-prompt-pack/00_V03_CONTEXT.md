# 00 — v0.3 Context (read after `AGENTS.md`, before every prompt)

You are extending **md2site 0.2.0 → 0.3.0** in https://github.com/Jayfraggs/md2site (branch `main`, PyPI: `md2site-cli`). The original rules in `AGENTS.md` still apply in full. This file adds to them; where they conflict, **this file wins for v0.3 work**.

Read, in this order: `AGENTS.md` → this file → `PRD_v0.3_delta.md` → `findings/PREPACK_FINDINGS.md` (skim) → the prompt you were given.

## What changed since v0.1
- 0.1/0.2 are shipped. Do **not** re-litigate their design; extend it. Existing tests and golden files are the contract — if a golden must change, say why in the commit message and in `docs/decisions.md`.
- Small sites (≤ ~150 pages) must keep **byte-identical HTML** unless a prompt explicitly changes markup (e.g. adding `data-callout`). Prompt 22 (nav) must not alter output for small sites.

## New standing rules (v0.3)
1. **Bounded cost.** No algorithm may be worse than O(n log n) in pages or links for typical operations. Per-page HTML size must not grow with total site size beyond a small bound (PRD delta §7). If you write a nested loop over pages/files/links, justify it in a comment or replace it with an index.
2. **Hostile input is normal input.** Any Markdown/front matter/filename/link must produce output + diagnostics, never a traceback, hang, or runaway memory. User-supplied regexes are not a thing; **our** regexes must be linear-time on adversarial input (no nested quantifiers over overlapping classes; prefer hand-written scanners for inline rules).
3. **Progressive enhancement.** New UI constructs (tabs, math, nav expansion, lightbox, backlinks) must remain readable with JavaScript disabled and must work from `file://`.
4. **No new runtime dependencies.** Allowed: `markdown-it-py`, `mdit-py-plugins`, `pygments`, `jinja2`, `watchdog`. Vendored static assets (e.g. KaTeX) are allowed if pinned (≥ 14 days old), licensed in `THIRD_PARTY_LICENSES.md`, and lazy-loaded only on pages that need them. **Dev-only extras** may be added to a `stress` extra: `hypothesis`, `pytest-timeout`, `psutil`; and an optional `browser` extra: `playwright`. Anything else needs a `docs/decisions.md` entry first.
5. **Feature registry.** `tests/implemented_features.txt` lists features that are done (one per line). The fixture-manifest runner skips cases for features not listed. **Your last step in each feature prompt is to add your feature names there; after that every manifest case for them must pass.**
6. **Stress budgets are tests.** Prompts 20–22 introduce a stress suite with time/memory budgets. Every feature prompt after 22 must (a) add its syntax/constructs to the stress corpus generators and the Hypothesis strategies, and (b) keep `pytest -m stress --stress-profile quick` green.
7. **Diagnostics are an API.** New diagnostic codes go through `diagnostics_catalog.py` (created in Prompt 27; until then, add them to the existing constants and `docs/`). Never repurpose an existing code's meaning.
8. **Docs move with code.** Each feature prompt updates the relevant page in `docs/`, `docs/configuration.md` (new keys), and `CHANGELOG.md` under `## [Unreleased]`. `md2site build docs --strict` must stay clean.
9. **Commit discipline** unchanged (Conventional Commits, push after each prompt, never force-push, never commit `_site/`). Keep commits small enough to review: one feature per commit.
10. **Report format** unchanged (what/where/tests/deviations/open questions/commit hashes) **plus** two lines: *measured stress numbers touched by this prompt* and *features added to `tests/implemented_features.txt`*.

## Fixtures from this pack
`fixtures/vitepress_links/` and `fixtures/mkdocs_syntax/` are the regression corpora (Markdown + `expected.json` manifests; format documented in `fixtures/README.md`). Prompt 19 copies them into `tests/fixtures/` verbatim and ports `fixtures/run_manifest.py` into a pytest module. **Never edit `expected.json` to make a test pass.** If you believe an expectation is wrong, stop, explain in the report, and propose the change separately.

## Definition of done (every v0.3 prompt)
Acceptance boxes checked · `pytest -q` green (default profile) · `pytest -m stress --stress-profile quick` green (from Prompt 21 on) · `ruff check` + `ruff format --check` clean · `md2site build docs --strict` clean · docs + CHANGELOG updated · pushed · report delivered.
