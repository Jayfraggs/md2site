# md2site v0.4 — Agent Prompt Pack (prompts 30–44)

Built from an **independent verification of md2site 0.3.0** (`findings/V03_VERIFICATION.md`): I re-measured the shipped release, ran its manifests, then pointed it at four new real-world doc sets. It includes your five v0.4 items and adds what the evidence says matters next.

## Verdict on v0.3
**The headline claims are real.** Same sandbox as my v0.2 probe: 1,000 pages 4.27 s → 0.80 s, 8,000 pages timeout → 5.7 s, avg page HTML 465 KB → 18 KB, 10k broken links > 75 s → 3.2 s, 10k ambiguous wikilinks 27.9 s → 0.55 s. All 57 v0.3 manifest cases pass against the shipped wheel; CI/stress/release/pages workflows are green; `0.3.0` is on PyPI; `docs --strict` is clean.

**What I found that the audit didn't:**
- **A silent wrong-link bug:** `[x](?q=term)` on a non-index page points at the directory *index* with no warning.
- URI schemes (`irc://`, `ftp://`, `ssh://`, `slack://`, `sms:`) are treated as local files; links to real files in dot-directories are "missing"; raw-HTML ids (`<a id>`, `<a name>`, `<span id>`) and footnote ids are not valid anchor targets.
- **`.mdx` is silently ignored** — Docusaurus `website/docs` (89 files) builds **zero pages with no message**.
- Real docs need more than v0.3 offers: attribute lists (87 lines / 25 files in mkdocs-material), YAML block scalars (all 13 front-matter warnings), `permalink` + `/docs/` prefixes (42 of Jekyll's 65 false `MD2S001`), mdBook directives (**707** `{{#include}}`/`{{#rustdoc_include}}` in the Rust book render as literal text), `SUMMARY.md`/`mkdocs.yml` navigation, Obsidian transclusion.
- Process: stress budgets have 4–7 % headroom on the machine they were calibrated on; the sdist is 9 MB because of a 7.4 MB video; one commit message was mangled by shell expansion; the browser suite has never run.

## What's in the pack
| File | Purpose |
|---|---|
| `00_V04_CONTEXT.md` | New standing rules (commit via `-F`, never weaken budgets, silent-behaviour-is-a-bug, `info` level, headroom rule) |
| `PRD_v0.4_delta.md` | Config keys, diagnostics `MD2S016–022`, contracts, budgets, tiers, success criteria |
| `findings/V03_VERIFICATION.md` | The evidence: like-for-like perf, corpora results, 8 reproducible bugs |
| `fixtures/` | **8 new regression corpora** + runner (see `fixtures/README.md`) |
| `30_v04_browser_ci_and_accessibility.md` | **Your item 2** + axe-core accessibility |
| `31_v04_link_and_anchor_hardening.md` | **Your item 5** + bugs B1–B4 + four new real-world corpora |
| `32_v04_front_matter_and_attr_lists.md` | **Your item 4** (YAML/TOML, optional PyYAML) + attribute lists |
| `33_v04_aliases_prefixes_redirects.md` | permalink/slug/redirect_from, `url_prefix`, `link_map`, `link_ignore` |
| `34_v04_suppression_baseline_doctor.md` | `info` level, ignores, baselines, `md2site doctor` |
| `35_v04_mdx_includes_foreign_syntax.md` | `.mdx` support, include directives, foreign-syntax detection |
| `36_v04_navigation_import.md` | `SUMMARY.md`, `mkdocs.yml`, `_sidebar.md` |
| `37_v04_flat_directories_and_headroom.md` | **Your items 1 and 3**: pagination + headroom + calibrated budgets |
| `38_v04_warm_cache_and_jobs.md` | incremental warm builds with an equivalence proof, `--jobs` |
| `39_v04_external_link_checker.md` | `check --external` |
| `40_v04_search_quality.md` | phrases, filters, fuzzy, stemming, CJK, relevance suite |
| `41_v04_obsidian_parity.md` | transclusion, block ids, tags, comments, foldable callouts |
| `42_v04_bundle_collections_feed.md` | single-file bundle, dated collections, Atom feed |
| `43_v04_extension_points_and_html_security.md` | sanitizer + XSS suite, extension points, CSP (COULD) |
| `44_v04_release_and_audit.md` | audit, hygiene, `0.4.0` |

## How to use it
1. Unzip **outside** `docs/` (e.g. `md2site-v0.4-prompt-pack/` at the repo root, untracked). `fixtures/` contains intentionally broken links; Prompt 31 installs it into `tests/fixtures/`.
2. One fresh agent session per prompt: *"Read `AGENTS.md`, `00_V04_CONTEXT.md` and `PRD_v0.4_delta.md`, then execute `NN_….md`."*
3. Order matters at the start (browser CI first, so every later UI change is covered; link fixes before features that depend on anchors). After 33, several prompts are independent.

```
30 → 31 → 32 → 33 → 34 ─┬→ 35 → 36 ─┐
                        ├→ 37 → 38 ─┤
                        ├→ 39 ──────┤→ 44
                        └→ 40 → 41 → 42 → 43 ─┘
```
36 needs 32 (YAML). 35's include machinery is reused by 41. 42 reuses 37's pagination. Parallel agents: separate worktrees, split by the "modules you own" lines.

## Suggested pacing (≈ 4 working days with fast agents)
| Block | Prompts | Gate |
|---|---|---|
| A. Trust | 30–34 | browser CI green; `link_edge_cases`, `attr_lists`, `frontmatter`, `jekyll_like` pass; `mkdocs-material` `MD2S009` = 0; `doctor` demo on all 5 corpora |
| B. Reach | 35–36 | `docusaurus` pages > 0; `rust-book` `{{#` leaks 0 with SUMMARY order; `mkdocs_nav` passes |
| C. Speed | 37–38 | headroom ≥ 20 % everywhere; warm rebuild ≤ 0.4 s; equivalence test green |
| D. Polish | 39–43 | external checker vs local server; relevance suite; vault fixture; bundle opens from `file://` |
| E. Ship | 44 | full stress + browser (3 engines) + real-world ratchets + audit; GO/NO-GO |

## If you fall behind
Cut order in `PRD_v0.4_delta.md §6`. Never cut 30, 31, 32, 33, 34, 37, 44.

## Things only you can do
- **Sign off ratchet changes** (rule 2 of the context) — the agent must stop rather than raise a baseline.
- **The 7.4 MB demo video:** Prompt 44 excludes it from the sdist and proposes a GitHub Release asset; removing it from *history* needs a force-push, which the rules forbid.
- **Publishing** runs through the existing release workflow when you tag.
- **A human look at the bundle and the dark/light screenshots** (Prompts 30 and 42 produce them).

## Quick checks you can run yourself
```bash
python fixtures/run_manifest.py fixtures/link_edge_cases      # shows the 6 starting failures on 0.3.0
python fixtures/run_manifest.py fixtures/jekyll_like -v
```
