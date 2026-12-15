---
title: {{title}}
status: {{status}}
owner: {{owner}}
date: {{date}}
tags: [plan]
sources: {{sources}}
prompt: {{prompt}}
---

# {{title}}

::: tldr
TODO: State the goal, recommended approach, and expected outcome.
:::

## Options Considered

::: compare Approach Options
### Option A: Incremental Rollout {.recommended}
- Lower migration risk and easy rollback.
- Ships value in small, testable slices.

### Option B: Big-Bang Rewrite
- Cleaner slate, but blocks parallel work.
- Higher integration risk near release.
:::

## Key Decisions

| Decision | Choice | Rationale |
|---|---|---|
| Scope | TODO: Option A | TODO: Minimizes blast radius |
| Rollout | TODO: Feature flag | TODO: Safe progressive enablement |

## Risks

- [High]{.badge .danger} TODO: Describe the highest-impact risk and its mitigation.
- [Medium]{.badge .warning} TODO: Describe secondary operational or schedule risks.

## Execution Checklist

- [ ] TODO: Finalize design review and dependencies
- [ ] TODO: Implement core changes with unit tests
- [ ] TODO: Verify documentation and rollout runbook

{.interactive}
