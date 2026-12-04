# md2site — Agent Prompt Pack

Everything your coding agent needs to build **md2site** (https://github.com/Jayfraggs/md2site) — a zero-bloat Markdown → static HTML docs framework and agent skill — in about one focused day.

## What's in the pack

| File | Purpose |
|---|---|
| `PRD_v1.2.md` | Authoritative spec: your PRD v1.1 plus every review addition (file:// fixes, diagnostics, `check --json`, edge cases, scope tiers) |
| `00_MASTER_CONTEXT.md` | Standing rules, repo layout, shared data model, pipeline. Becomes the repo's `AGENTS.md` in Prompt 01 |
| `01_scaffold_and_cli_skeleton.md` | Repo bootstrap (the repo already has a commit), packaging, CLI stubs, CI smoke |
| `02_config_scanner_titles_nav.md` | Config, scanner, front matter, titles, ordering, nav tree, relative prefixes |
| `03_markdown_engine.md` | markdown-it-py setup, alerts, fences (Pygments/Mermaid), anchors, TOC data |
| `04_link_rewriter_and_diagnostics.md` | **The core feature**: link/wikilink/asset/source-file resolution + structured diagnostics |
| `05_templates_theme_ui.md` | Jinja templates, theme tokens, no-flash toggle, sidebar, TOC, copy button |
| `06_search_mermaid_assets.md` | `search-index.js` + Ctrl/Cmd+K modal, vendored Mermaid, asset emission |
| `07_build_init_check_watch.md` | Pipeline orchestration, `init`, `build`, `check`, `watch` + live reload, perf |
| `08_agent_skill_and_hooks.md` | `SKILL.md`, `init --with-skill`, `md2site hook`, AGENTS.md snippet |
| `09_tests_fixtures_perf.md` | Fixture tree, golden tests, site crawler, perf test |
| `10_readme_docs_image.md` | Project README (with your overview sketch, fully described) + dogfooded docs |
| `11_ci_release_ship.md` | CI matrix, packaging, tag, GitHub release, PyPI |
| `12_final_audit.md` | PRD traceability audit + adversarial pass before you announce |
| `assets/md2site-overview.jpg` | Your sketch. Prompt 01 copies it to `docs/assets/` |

## How to use it

1. Put this folder somewhere your agent can read (or paste files as needed).
2. Start a fresh agent session per prompt. Begin each with: *"Read `00_MASTER_CONTEXT.md` and `PRD_v1.2.md`, then execute `NN_….md`."* After Prompt 01 the rules live in the repo's `AGENTS.md`, so later sessions can just say *"Read AGENTS.md, then execute `NN_….md`."*
3. Run the prompts **in order**, with one exception: **04 and 05 can run in parallel** (different files; use separate git worktrees if you run two agents). Everything else is sequential.
4. Review at the **gates** below before starting the next phase. They take minutes and save hours.

```
01 → 02 → 03 ─┬→ 04 ─┐
              └→ 05 ─┴→ 06 → 07 → 08 → 09 → 10 → 11 → 12
```

## Suggested schedule (ship by end of Sat 2026-12-05)

| Block | Prompts | Gate before moving on |
|---|---|---|
| A. Foundation | 01, 02, 03 | `md2site build` on a toy folder produces plain pages; tests green |
| B. Core | 04 ∥ 05 | `md2site check --json` flags a seeded broken link; open a built page via `file://` and confirm layout + theme toggle |
| C. Features | 06, 07 | Search works from `file://`; Mermaid renders; `watch` reloads on save |
| D. Agent loop + quality | 08, 09 | Hook returns exit 2 + stderr on a broken link; crawler test passes |
| E. Ship | 10, 11, 12 | Manual `file://` pass in Chromium + Firefox; tag `v0.1.0` |

## If you fall behind: the cut line
Scope tiers are in `PRD_v1.2.md §11`. Cut from the bottom, in this order: `source_link_mode: auto` → `autolink_code_paths` → incremental `watch` (keep full rebuild) → golden tests (keep the crawler + resolver tests) → `hook` → `watch` entirely. **Never cut:** link resolver + diagnostics, `check --json/--strict`, search (`.js` index), theming, README with image, CI, release.

## Things only you can do (the agent can't)
- **PyPI name:** `md2site` is **already taken** on PyPI (an unrelated static-site generator, last checked 2026-12-04). The pack uses **`md2site-cli`** as the distribution name (it returned 404, i.e. free, at the same check). Command and import package stay `md2site`. Change it in Prompt 01 if you prefer another name.
- **PyPI publishing:** create the project / configure Trusted Publishing for the GitHub repo (Prompt 11 lists the exact steps). Fallback that needs nothing: `pipx install git+https://github.com/Jayfraggs/md2site.git`.
- **License:** the pack defaults to MIT, © Jayfraggs. Change it in Prompt 01 if you want something else.
- **Final browser check** on `file://` (Prompt 11 has the checklist). Agents can't truly see your browsers.

## Tips
- If an agent starts adding features, tell it: *"Stop. Re-read the 'Out of scope' section of the current prompt and revert anything outside it."*
- Ask for the **report** at the end of every prompt; it's your review checklist.
- The agent should keep `docs/decisions.md` current — skim it at each gate.
