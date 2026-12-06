# md2site v0.3 — Agent Prompt Pack (prompts 19–29)

Continues the first pack (prompts 01–12) and the v0.2 pack (13–18). Built from a **measured review of md2site 0.2.0** (`findings/PREPACK_FINDINGS.md`): it fixes the real bugs found, adds the missing real-world features, and adds a **stress-test suite** so regressions in speed, memory, safety and correctness fail loudly from now on.

## What the review found (headlines)
- **Quadratic scaling:** 1,000 pages → 4.3 s, 2,000 → 16 s, 4,000 → 67 s, 8,000 → timeout. Every page embeds the *entire* sidebar: 1.9 GB of HTML for 4,000 tiny pages.
- **False-positive broken links:** `vuejs/docs` gave 754 warnings, mostly valid extensionless / `.html` links.
- **Pathological inputs** that stall: 10k broken links over 3k files (> 75 s), 10k ambiguous wikilinks (28 s), 5 MB unclosed front matter (5.5 s, 339 MB). No crashes anywhere.
- **Missing syntax and metadata:** math, `!!!`/`:::` admonitions, tabs, bare-URL autolinks, `{#id}`, code titles; no description/OG/favicon/404/sitemap.

## What's in the pack
| File | Purpose |
|---|---|
| `00_V03_CONTEXT.md` | New standing rules for v0.3 (read after `AGENTS.md`) |
| `PRD_v0.3_delta.md` | Spec delta: config keys, diagnostics `MD2S012–015`, markup contracts, budgets, tiers |
| `findings/PREPACK_FINDINGS.md` | Measured evidence + seed scripts |
| `fixtures/` | **Regression corpora** `vitepress_links` and `mkdocs_syntax` + manifests + reference runner |
| `19_v03_clean_links.md` | Extensionless / `.html` / dotted / trailing-slash link resolution; `link_style` |
| `20_v03_stress_harness_and_adversarial.md` | **Stress suite part 1**: harness, budgets, scaling, hostile-input corpus, ReDoS linearity, chaos & filesystem edges |
| `21_v03_stress_fuzz_server_realworld.md` | **Stress suite part 2**: Hypothesis properties, server/watch stress, real-world corpora ratchet, browser smoke, nightly CI |
| `22_v03_scalability_and_perf.md` | Fix the quadratic nav, caches, search sharding, diagnostics flood; flip the strict-xfails |
| `23_v03_inline_markdown_extensions.md` | Autolinks, `{#id}`, `[TOC]`, code-fence meta, mark/sub/sup, emoji, deflist |
| `24_v03_admonitions_containers_tabs.md` | `!!!`, `???`, `:::`, tabs, `MD2S015` |
| `25_v03_math.md` | KaTeX (MathML output), delimiter rules, `MD2S014` |
| `26_v03_site_metadata_and_files.md` | Description/OG/favicon/canonical/lang, `404.html`, `sitemap.xml`, `robots.txt`, passthrough files |
| `27_v03_agent_features.md` | `explain`, diagnostics catalog, `llms.txt`, patch suggestions, SKILL.md refresh |
| `28_v03_reader_polish_and_graph.md` | Backlinks, edit link, tags, last-updated, graph, lightbox, contrast test |
| `29_v03_release_and_audit.md` | Full stress run, docs sync, `0.3.0` release, audit, GO/NO-GO |

## How to use it
1. Unzip the pack **outside the tracked docs** — e.g. at the repo root as `md2site-v0.3-prompt-pack/` (add it to `.git/info/exclude` while you work) — so the agent can read it. **Do not put `fixtures/` under `docs/`:** it contains intentionally broken links and would make `md2site build docs --strict` fail (Prompt 19 installs the fixtures into `tests/fixtures/` for you). When you're done, copy only prompts `19`–`29` and `PRD_v0.3_delta.md` into `docs/prompts/` / `docs/`, next to prompts 01–18, as before.
2. One fresh agent session per prompt. Start each with: *"Read `AGENTS.md`, `00_V03_CONTEXT.md` and `PRD_v0.3_delta.md`, then execute `NN_….md`."*
3. Run **in order** — the order is deliberate: correctness fix (19) → safety net (20–21) → performance fix proven by the net (22) → features (23–28) → release (29). 23–28 are mostly independent; if you run parallel agents, use separate worktrees and assign by file ownership (each prompt lists the modules it owns).

```
19 → 20 → 21 → 22 ─┬→ 23 → 24 → 25 ─┐
                   └→ 26 → 27 → 28 ─┴→ 29
```

## Suggested pacing (≈ 3 working days with fast agents)
| Block | Prompts | Gate |
|---|---|---|
| A. Credibility | 19–22 | `vitepress_links` all PASS; stress `quick` green; 4,000-page build ≤ 6 s; optional tag `v0.3.0rc1` |
| B. Syntax | 23–25 | `mkdocs_syntax` inline/blocks/math cases PASS; `mkdocs-material` leaked-syntax count 0 |
| C. Publish + agents | 26–28 | metadata/sitemap/llms cases PASS; `md2site explain` and `--suggest-patch` demo on `site_broken` |
| D. Ship | 29 | full stress profile + real-world ratchet green; manual `file://` pass; GO/NO-GO |

## If you fall behind
Cut order in `PRD_v0.3_delta.md §6`. Never cut 19–22, the MUST rows of 23/24, or 29.

## Things only you can do
- **Decide ratchet updates.** The real-world corpora tests record a warning-count baseline that may only go *down*; raising it needs your sign-off.
- **Large media in git:** `docs/assets/gemini_generated_video_*.mp4` (~6 MB) is committed and copied into every build. The pack recommends moving it to a GitHub Release asset, but removing it from *history* needs a force-push, which the agent rules forbid — your call.
- **Publish:** the existing release workflow handles PyPI (`md2site-cli`) once you tag.
- **Final browser pass** on `file://` (Prompt 29 has the checklist).

## Tips
- If an agent starts "improving" things outside its prompt: *"Stop. Re-read Out of scope and revert anything outside it."*
- Ask for the **report**; its *measured stress numbers* line is your review checklist.
- `python fixtures/run_manifest.py fixtures/vitepress_links` is a 20-second sanity check you can run yourself at any time.
