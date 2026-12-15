---
title: {{title}}
status: {{status}}
owner: {{owner}}
date: {{date}}
tags: [runbook]
sources: {{sources}}
prompt: {{prompt}}
---

# {{title}}

::: tldr
TODO: State when to run this procedure and what steady state looks like afterward.
:::

## Preflight Checklist

- [ ] [Required]{.badge .danger} TODO: Confirm backup or snapshot exists
- [ ] TODO: Verify target environment and maintenance window

{.interactive}

## Procedure

::: steps open
1. **Verify current state**
   ```bash
   echo "TODO: replace with read-only health check command"
   ```
2. **Apply change**
   ```bash
   echo "TODO: replace with idempotent operation command"
   ```
3. **Confirm recovery**
   ```bash
   echo "TODO: replace with post-change verification command"
   ```
:::

## Rollback

- [Fallback]{.badge .warning} TODO: Document exact steps to revert if verification fails.
