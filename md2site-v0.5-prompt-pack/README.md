# md2site v0.5 — Agent Prompt Pack (prompts 45–54)

Built from a **gap analysis of md2site 0.4.0 against "The unreasonable effectiveness of HTML"** (`findings/V04_GAPS_FROM_HTML_EFFECTIVENESS.md`). This pack covers the two slices I estimated at ~27–31 agent hours: the **cheap wins** (the components those artifact pages are built from) and the **core thesis** (real HTML files as first-class pages). The bigger design surfaces are deliberately left for v0.6 (below).

## What the pack delivers
| # | Prompt | Ships | Est. |
|---|---|---|---|
| 45 | Component foundation, badges, TL;DR | component **catalog** (single source of truth), conditional-JS mechanism, theme tokens, `[text]{.badge .danger}` bracketed spans, TL;DR, `md2site components` | 3 h |
| 46 | Page header & provenance | status/owner/date/branch/commit strip, **"Files read" chips**, **prompt panel with Copy**, **Copy as Markdown** (lazy payloads), staleness | 3 h |
| 47 | Structure components | collapsible **steps** with `file:line` chips, **compare** (pros/cons, recommended), **timeline** | 3 h |
| 48 | Interactive tables, checklists, glossary | sortable/filterable tables (today the class does nothing), persistent checklists, abbreviations + site glossary (today the definitions leak) | 3.5 h |
| 49 | Charts & stats | `chart` fence → accessible build-time SVG (bar/line/sparkline), data-table fallback, metric cards | 3.5 h |
| 50 | Safe SVG | allowlisted SVG under `sanitize` (today every SVG is dropped), inline SVG figures + Copy SVG, ≥ 40-vector XSS suite | 2.5–3 h |
| 51 | **HTML artifact pages** | `.html` files become pages: metadata, search, link/resource checks, sandboxed embed + standalone, hash forwarding | 5 h |
| 52 | Cards & galleries | `::: cards`, `::: gallery` grouped by tag/folder/status with counts | 2.5 h |
| 53 | Templates, catalog, recipes | `md2site new` ×11 templates, generated docs, SKILL **RECIPES** | 3.5 h |
| 54 | Release & audit | zero-cost proof, axe/contrast/XSS/isolation audits, `0.5.0` | 4 h |
Total ≈ 33–35 agent hours (≈ 1–1.5 weeks at your v0.3→v0.4 pace, plus your review at the gates).

## Files
| File | Purpose |
|---|---|
| `00_V05_CONTEXT.md` | New standing rules: **zero cost when unused**, one component catalog, accessibility as "done", exact class contracts, trust boundaries, never modify source files, determinism |
| `PRD_v0.5_delta.md` | Config keys, diagnostics `MD2S023–027`, **markup contracts**, tiers, budgets, success criteria |
| `findings/V04_GAPS_FROM_HTML_EFFECTIVENESS.md` | The evidence: pattern → what 0.4.0 does (probed) → which prompt fixes it |
| `fixtures/` | **6 regression corpora** + reference runner (new `search_index` case type); baseline vs 0.4.0 recorded |
| `45_…` – `54_…` | The prompts |

## How to use it
1. Unzip **outside** `docs/` (fixtures contain intentional breakage; Prompt 45 installs them into `tests/fixtures/`).
2. One fresh agent session per prompt: *"Read `AGENTS.md`, `00_V05_CONTEXT.md` and `PRD_v0.5_delta.md`, then execute `NN_….md`."*
3. Order: 45 first (catalog, tokens, JS helper). Then 46 → 47 (steps reuse the file chips). 48, 49, 50 are independent of each other once 45 is in. 51 needs 45/46. 52 needs 51. 53 needs everything. 54 last.

```
45 → 46 → 47 ─┐
45 → 48 ──────┤
45 → 49 ──────┼→ 52 → 53 → 54
45 → 50 ──────┤
46 → 51 ──────┘
```
Parallel agents: separate worktrees, split by the "modules you own" lines (48/49/50 are the safest to parallelize).

## Pacing
| Block | Prompts | Gate |
|---|---|---|
| A. Vocabulary | 45–47 | `components_basic` badge/tldr/steps/compare/timeline cases PASS; `md2site components --json` works; byte-identical proof for untouched pages |
| B. Interactive & visual | 48–50 | `interactive`, `charts`, `svg_safe` manifests PASS; axe clean; SVG vector suite green on 3 engines |
| C. Artifacts | 51–52 | `html_artifacts` manifest PASS incl. gallery; **sandbox isolation test green on 3 engines**; decision record reviewed by you |
| D. Agents & ship | 53–54 | all 11 templates build `--strict`; zero-cost table clean; GO/NO-GO |

## If you fall behind
Cut order in `PRD_v0.5_delta.md §6`. **Never cut** 45, 46, 51, 54.

## Where I'd look hardest (my honest risk list)
1. **Prompt 51's sandbox decisions.** `allow-same-origin` excluded by default means artifacts can't use `localStorage` — good for safety, annoying for "state-keeping" artifacts. The prompt makes the agent test and record the trade-off, but **you** should read that decision record.
2. **Clipboard from inside the sandboxed frame** needs the iframe `allow="clipboard-write"` attribute (the writeup's pages all end in "copy" buttons). It's in the contract and in the browser tests; Firefox/WebKit may only offer fallbacks.
3. **Zero-cost rule** is the thing most likely to slip (a "harmless" CSS/markup tweak on every page). Prompt 54 hashes 0.4.0 vs 0.5.0 output for every fixture and corpus — a changed unaffected page is a blocker.
4. **Chart determinism** (float formatting, tick maths) across Linux/macOS/Windows; byte-golden tests are in the prompt.

## v0.6 backlog (not in this pack; ≈ 28–30 agent hours)
Slide-deck mode · sandboxed widget API + export-helper protocol · annotation/feedback overlay (export comments for an agent) · quiz and "choices → generated reply" blocks · per-line code annotations (`// [!code …]` markers still leak) · Mermaid click-through (blocked by `securityLevel: strict`) · generated design-system page from theme tokens · single-file bundle + dated collections + Atom feed (carried over from v0.4) · artifact auto-resize and thumbnails.

## Quick checks you can run yourself
```bash
python fixtures/run_manifest.py fixtures/html_artifacts        # 6/17 pass on 0.4.0
python fixtures/run_manifest.py fixtures/components_basic --verbose   # 0/11 on 0.4.0
```
