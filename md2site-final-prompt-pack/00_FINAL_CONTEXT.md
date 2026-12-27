# 00 — Final-pack Context (read after `AGENTS.md`, before every prompt)

This is the **last prompt pack** for md2site. It adds four features and then **stabilizes and hands the project off**. `AGENTS.md`, `00_V03_CONTEXT.md`, `00_V04_CONTEXT.md` and `00_V05_CONTEXT.md` apply in full (commit via `git commit -F`; never weaken budgets/ratchets/manifests; silent behaviour is a bug; zero cost when unused; one component catalog; accessibility is part of "done"; exact class contracts; trusted vs untrusted markup; determinism; feature registry; linearity + Hypothesis + stress + browser for every new parser/behaviour; no new runtime dependencies). This file adds to them; where they conflict, **this file wins**.

Read in order: `AGENTS.md` → this file → `PRD_final_delta.md` → `findings/BASELINE_AND_CONCEPTS.md` → your prompt.

## Spirit of this pack
**Finish, don't expand.** Four features, done carefully; then make the project safe to leave alone and easy to resume. No scope creep, no "while I'm here" refactors outside the prompt. Anything tempting goes to `docs/roadmap.md` under "ideas, not committed".

## Standing rules added
1. **Prerequisite check first.** Before coding, confirm the v0.5 pieces your prompt needs exist (table in `findings/BASELINE_AND_CONCEPTS.md`). If one is missing, implement the *minimal* version of it (e.g. the conditional-JS mechanism of Prompt 45) and record that in `docs/decisions.md`; do not silently build a parallel mechanism.
2. **Zero cost relative to 0.5.0.** Pages that use none of this pack's constructs must be byte-identical to their 0.5.0 output (CSS/JS file changes are allowed only where listed; new JS loads only on pages that need it). Prompt 61 proves it by hashing 0.5.0 vs final output for every fixture and corpus.
3. **Threat model before code for anything that runs code.** Widgets execute author-supplied JavaScript. Prompt 58 starts with `docs/threat-model.md`; the implementation must match it, and Prompt 59 attacks it.
4. **Default-deny.** Widgets are off under `html_policy: sanitize|escape`, sandboxed without `allow-same-origin`, under an inner CSP with `connect-src 'none'`, with message validation and rate limits. Relaxing any of that needs an explicit config key and a documented warning.
5. **Stability labels.** Every catalog entry, config key, CLI command and diagnostic gets `stability: stable | experimental`. In this pack: code annotations, Mermaid click, design system, tokens export = `stable`; **widgets = `experimental`** (protocol version 1 may change in minor releases until proven in the wild).
6. **Maintenance notes.** Every prompt adds a short section for its subsystem to `docs/maintaining.md` (created in Prompt 55): how it works in five lines, how to test it, sharp edges, pinned assets. Prompt 60 consolidates.
7. **Feature registry names added:** `code_markers`, `code_notes`, `mermaid_links`, `mermaid_notes`, `mermaid_click_safety`, `design_system`, `design_tokens`, `theme_contrast_lint`, `widgets`, `widget_escaping`, `widget_policy`. Register only when every manifest case passes.
8. **Diagnostics `MD2S028`–`MD2S031`** are defined in `PRD_final_delta.md §4`; add all four to the catalog in Prompt 55 so later prompts only use them.
9. **Report format** as before, plus a *maintenance notes* line (what a future maintainer must know) and the *byte-identity evidence vs 0.5.0*.

## Definition of done (every prompt here)
Acceptance boxes checked · `pytest -q` green · stress quick green with headroom · `pytest -m browser` green (three engines nightly) · your manifests pass and are registered · ratchets only decreased · `ruff` clean · `md2site build docs --strict` clean · catalog + generated docs + config docs + `docs/maintaining.md` section + `CHANGELOG.md` updated · pushed via `git commit -F` · report delivered.
