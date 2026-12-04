# Prompt 01 — Scaffold, packaging, CLI skeleton

**Goal:** a clean, installable, lint-and-test-green package skeleton in the existing repo, with the rules and spec checked in so every later session starts with the right context.
**Depends on:** nothing. **Read first:** `00_MASTER_CONTEXT.md`, `PRD_v1.2.md` §1, §4, §5.
**Time box:** ~45 min.

## Context
`https://github.com/Jayfraggs/md2site.git` already has one commit on `main`. Its contents are unknown to you.

## Tasks
1. **Inspect the repo first.** Clone it, run `git log --oneline` and list the files. Summarize what exists in your report. Keep anything useful (e.g. an existing `README.md` or `LICENSE`); never delete files you have not read. If a file conflicts with this prompt, merge rather than replace and note it in `docs/decisions.md`.
2. **`pyproject.toml`** (hatchling, `src/` layout):
   - `name = "md2site-cli"`, `version = "0.1.0.dev0"` (single-sourced from `src/md2site/__init__.py`), `requires-python = ">=3.11"`.
   - Runtime deps: `markdown-it-py>=3`, `mdit-py-plugins>=0.4`, `pygments>=2.17`, `jinja2>=3.1`, `watchdog>=4`.
   - Extras: `dev = ["pytest>=8", "ruff", "build"]`.
   - Console scripts: `md2site = "md2site.cli:main"` **and** `md2site-cli = "md2site.cli:main"` (so `uvx md2site-cli build` works).
   - Make sure `templates/`, `static/` (including `vendor/`) and `skill/` are included in the wheel and sdist.
   - Classifiers, license (MIT), URLs pointing at the GitHub repo.
3. **Package skeleton** under `src/md2site/`: the modules listed in the master context layout, each with a docstring and minimal stubs (no logic yet). `__main__.py` calls `cli.main()`.
4. **`cli.py`** with `argparse`: subcommands `init`, `build`, `check`, `watch`, `hook`, plus `--version`, with *every flag from PRD §5 already declared* (so later prompts only fill in behaviour). Each stub prints `md2site <cmd>: not implemented yet` to **stderr** and exits `2`. `main(argv: list[str] | None = None) -> int` must be testable without `sys.exit`.
5. **Repo hygiene:**
   - `.gitignore` (Python, venvs, `_site/`, `dist/`, `.pytest_cache/`, `.ruff_cache/`, editors).
   - `LICENSE` (MIT, © Jayfraggs, 2026) unless one exists.
   - `AGENTS.md` = the **"Standing rules" + layout + data model + pipeline** sections of `00_MASTER_CONTEXT.md` (copy verbatim). Also create `CLAUDE.md` containing just `@AGENTS.md`.
   - `docs/PRD.md` = `PRD_v1.2.md` (verbatim). `docs/decisions.md` and `docs/TODO.md` with a header and one example line each.
   - `docs/assets/md2site-overview.jpg` = `assets/md2site-overview.jpg` from this pack (binary copy).
6. **Tooling:** `ruff` config in `pyproject.toml` (line length 100, rules `E,F,I,UP,B,SIM`), pytest config (`testpaths = ["tests"]`).
7. **Smoke tests** in `tests/test_cli_smoke.py`: `--version` output, each subcommand returns `2` with the stub message, unknown flag → argparse error code `2`.
8. **Minimal CI** `.github/workflows/ci.yml`: Ubuntu, Python 3.12, `pip install -e ".[dev]"`, `ruff check .`, `ruff format --check .`, `pytest -q`. (Prompt 11 expands this.)

## Acceptance criteria
- [ ] `python -m venv .venv && pip install -e ".[dev]"` succeeds on a clean checkout.
- [ ] `md2site --version` prints `0.1.0.dev0`-style version; `python -m md2site --version` too.
- [ ] `md2site build` exits `2` with the stub message on stderr and nothing on stdout.
- [ ] `ruff check .`, `ruff format --check .`, `pytest -q` all pass locally.
- [ ] `AGENTS.md`, `CLAUDE.md`, `docs/PRD.md`, `docs/decisions.md`, `docs/TODO.md`, `docs/assets/md2site-overview.jpg` exist and are committed.
- [ ] `python -m build` produces a wheel containing `md2site/templates/`, `md2site/static/`, `md2site/skill/` placeholders (add `.gitkeep`/placeholder files so they are included).

## Out of scope
Any real logic, templates, CSS, or JS. Do not write the README yet (Prompt 10).

## Commit / handoff
`chore: scaffold package, CLI skeleton, agent rules and spec` → push to `origin main`. Then deliver the report (see master context rule 10), including the summary of what was already in the repo.
