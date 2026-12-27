# md2site — Final Prompt Pack (prompts 55–61)

The **last** pack. Four finishing features, then stabilization and a proper handoff so the project can be left alone.

## The four features, in plain language
| Feature | What it is | Example |
|---|---|---|
| **Per-line code annotations** | Notes attached to *individual lines* of a code block, written in plain Markdown. Markers in comments mark lines as added / removed / warning / error / focus / highlighted; numbered callouts like `// (1)` open a note when clicked (the numbered list under the block is the no-JS/print version). | A "what changed" page where `+` lines are green, `−` lines red, and ① explains a tricky line. |
| **Mermaid click-through** | Boxes in a diagram become clickable: jump to a docs page, or show an explanation. md2site keeps Mermaid's security **strict** (its own `click` is off), so it parses `click` lines itself, validates the links at build time, and wires the behaviour safely. | Click "Deploy" in a pipeline diagram → opens the Deploy docs page; click "Parse" → panel explaining it. |
| **Generated design-system page** | A living style guide built from your site's *actual* theme: swatches (light + dark), contrast ratios with pass/fail, type scale, every component in both themes, token downloads (W3C JSON + CSS) — and a linter that flags low-contrast custom colours and suggests a fix. | Drop `::: design-system all` on a page; run `md2site tokens`. |
| **Sandboxed widget API** *(experimental)* | A small interactive mini-app embedded **inside a page**: a slider, a calculator, a toggle board. Its code runs in a locked-down iframe that can't touch the page, read storage, or use the network; it talks to the page only through a tiny validated message protocol (ready / resize / save state / stage an export / announce). The **page** owns the Copy / Download / Reset buttons. | A rate-limit tuner: drag a slider, hit the page's "Copy result" button. (A v0.5 *HTML artifact* is a whole page; a *widget* is a small piece inside a Markdown page.) |

## Prerequisite — please read
`main` is still **0.4.0**; the v0.5 pack (components, provenance, artifacts, templates) hasn't landed. This pack uses pieces of it (conditional JS, `copyText`, the component catalog, tokens, contrast harness). **Run the v0.5 pack first** — at minimum Prompt 45. `findings/BASELINE_AND_CONCEPTS.md` lists exactly what each prompt needs.

## What's in the pack
| # | Prompt | Ships | Est. |
|---|---|---|---|
| 55 | Code annotations | `[!code …]` markers, numbered notes, copy rules, `MD2S025` misuse reports; creates `docs/maintaining.md` | 4 h |
| 56 | Mermaid click-through | `click` parsing + safe link resolution, diagram notes, runtime wiring, Mermaid-upgrade guard test | 3.5 h |
| 57 | Design system | token model, contrast engine + `MD2S028` linter with suggestions, the page, DTCG/CSS export, `md2site tokens` | 4 h |
| 58 | Widgets I | **threat model first**, fence → sandboxed iframe, inner CSP, SDK, host bridge, state, export toolbar, policy | 5 h |
| 59 | Widgets II | ≥ 60-attempt hostile-widget suite on 3 engines with canary servers, lint hints, template, `SECURITY.md` | 3.5 h |
| 60 | Stabilization | stability labels, config/JSON schemas, **markup contract goldens**, CLI help goldens, deprecation plumbing, dead-code triage, dependency bounds + bots, maintainer handbook, `STATE.md`, roadmap, agent-resumption kit | 5 h |
| 61 | Final release | zero-cost proof vs 0.5.0, full audits, RC → **human soak** → final, `HANDOFF.md` | 4 h + soak |
Total ≈ 29 agent hours (~1 week), plus a week of your soak.

## Files
| File | Purpose |
|---|---|
| `00_FINAL_CONTEXT.md` | Rules: finish-don't-expand, prerequisite check, threat model before code, default-deny, stability labels, maintenance notes |
| `PRD_final_delta.md` | Config keys, diagnostics `MD2S028–031`, **contracts** (markers, Mermaid, design system, **widget protocol v1**), the **stability promise**, budgets, non-goals, success criteria |
| `findings/BASELINE_AND_CONCEPTS.md` | The four features explained; what `main` does today (probed) |
| `fixtures/` | 4 regression corpora (`code_annotations`, `mermaid_click`, `design_system`, `widgets`) + runner; baseline vs 0.4.0 recorded |
| `55_…` – `61_…` | The prompts |

## How to use it
1. Unzip outside `docs/` (fixtures contain intentional breakage; Prompt 55 installs them into `tests/fixtures/`).
2. One fresh agent session per prompt: *"Read `AGENTS.md`, `00_FINAL_CONTEXT.md` and `PRD_final_delta.md`, then execute `NN_….md`."*
3. Order: 55 → 56 → 57 are independent after 55's setup (55 creates the fixtures and `docs/maintaining.md`); **58 before 59**; 60 after all; 61 last.
```
55 ─┬→ 56 ─┐
    ├→ 57 ─┼→ 60 → 61
    └→ 58 → 59 ┘
```

## Decisions that are yours
1. **Version number.** Prompt 61 stops and asks: **`1.0.0`** (adopt the stability promise — I'd recommend it if you'll keep using the tool) or **`0.6.0`** (same code, "intended not guaranteed"). It releases a pre-release first either way.
2. **Widgets in or out.** If, after reading `docs/threat-model.md` (written first in Prompt 58), you're not comfortable shipping a code-execution surface, cut **58 and 59 together** and release without widgets — nothing else depends on them.
3. **Soak.** After the RC, use it on three real doc sets for about a week (plan in `docs/soak-checklist.md`) before the final tag.

## Where I'd look hardest
1. **Prompt 58's CSP decision.** Iframes loaded via `srcdoc` *inherit* the page's CSP, so the site-level CSP option can block widget scripts. The prompt makes the agent test it on 3 engines and choose between hash-allowlisting and disabling widgets under CSP — read that decision record.
2. **Prompt 59's findings list.** The adversarial suite is the real security proof; every finding is reported even if fixed.
3. **Prompt 56's id-mapping.** Mermaid generates its own node ids; the mapping is derived from the vendored version and guarded by a test so a future Mermaid upgrade fails loudly in CI instead of silently breaking clicks.
4. **Prompt 57's CSS selector change** (theme rules must key off `[data-theme]` on *any* element so light/dark specimens can sit side by side). It changes CSS bytes (listed), not page HTML.

## Dropped for good (written into `docs/roadmap.md` as "not planned")
Slide-deck mode · annotation/feedback overlay · quiz and reply-assembler blocks · single-file bundle, dated collections, Atom feed · plugin system · versioned docs · i18n routing. Prompt 60 records a one-line reason for each.

## Quick checks you can run yourself
```bash
python fixtures/run_manifest.py fixtures/widgets          # 4/12 on 0.4.0
python fixtures/run_manifest.py fixtures/mermaid_click --verbose
```
