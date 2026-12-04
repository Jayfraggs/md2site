# Prompt 08 — Agent skill, hook, and AGENTS.md snippet

**Goal:** make md2site a first-class tool for AI coding agents so the "edit Markdown → verify → rebuild" loop is automatic.
**Depends on:** 07. **Read first:** `AGENTS.md`, `PRD_v1.2.md` §3, §6.4, §10.
**Time box:** ~60 min.

## Tasks
1. **`src/md2site/skill/SKILL.md`** (also copied to the repo at `skills/md2site/SKILL.md` or referenced from docs — your call, record it in `docs/decisions.md`). Use YAML front matter with `name: md2site` and a `description` that triggers when an agent creates/edits Markdown in a repo containing `md2site.config.json` (or a `docs/` tree) or when the user wants to preview docs as HTML. Body (keep it under ~120 lines, imperative, no fluff):
   - **Workflow:** after creating or editing any `.md`: run `md2site check --json`; fix every diagnostic (use `suggestion`); then run `md2site build`. Never hand-edit `_site/`. Never commit `_site/`.
   - **Writing rules for link-safe docs:** prefer relative links to `.md` files; use `[[Wikilinks]]` only if the project already does; link source files with relative paths (e.g. `[server](../src/server.py#L42)`); put images next to the doc or under `docs/assets/`; use ` ```mermaid ` for diagrams; alerts via `> [!NOTE]`; optional front matter fields (`title`, `order`, `hidden`, `draft`, `aliases`).
   - **Diagnostics cheat-sheet:** table of `MD2S001`–`MD2S010` with the usual fix.
   - **Commands:** init/build/check/watch with the one-liners agents need; mention `uvx --from md2site-cli md2site …` for no-install use (note: valid once the package is published).
2. **`init --with-skill`:** copy the packaged `SKILL.md` to `<git root>/.claude/skills/md2site/SKILL.md` (create dirs; never overwrite without `--force`; idempotent; clear message of what was written). Access the packaged file via `importlib.resources`.
3. **`md2site hook`** (`hook.py`): reads a JSON payload from **stdin** (agent post-edit hook). Extract `tool_input.file_path` (also tolerate `file_path`/`path` at top level). If the file ends in `.md`/`.markdown` and lies under a docs dir that has (or implies) an md2site config, run the `check` + quiet `build`:
   - No problems → print nothing, exit `0`.
   - Diagnostics → print the compact human report to **stderr** and exit **`2`** (this is the convention coding-agent hooks use to feed stderr back to the model).
   - Not a Markdown file / no docs project / malformed stdin → exit `0` silently (a hook must never break the agent's flow).
   - Must finish fast; reuse the normal pipeline, no watch/server.
4. **Docs for agent users** in `docs/agents.md`:
   - A copy-paste **`AGENTS.md`/`CLAUDE.md` snippet** (5–8 lines) for repos that don't use skills.
   - A hook configuration example for a coding agent that supports post-edit hooks (e.g. Claude Code `PostToolUse` with matcher `Write|Edit|MultiEdit` running `md2site hook`). **Before documenting exact config keys, check the agent's current official hooks documentation** and state the doc URL you verified against; if you cannot verify, say so in the page instead of guessing.
   - The `watch` alternative (leave `md2site watch` running).
5. **Tests:** `init --with-skill` (writes, idempotent, `--force`); `hook` with fixture payloads — non-md file → 0/silent; md file with a broken link → exit 2 + stderr contains the code and file:line; clean md → 0/silent; garbage stdin → 0/silent; relative vs absolute `file_path`; file outside any docs dir → 0/silent.

## Acceptance criteria
- [ ] `echo '{"tool_input":{"file_path":"docs/a.md"}}' | md2site hook` behaves as specified for clean and broken docs.
- [ ] `SKILL.md` has valid front matter and fits the length budget; its commands actually work as written (run each once and note it in the report).
- [ ] `docs/agents.md` states which external docs were verified (or that verification wasn't possible).
- [ ] `ruff` + tests green.

## Out of scope
Auto-editing agent settings files (print/document snippets only), MCP servers, `llms.txt`.

## Commit / handoff
`feat(agent): SKILL.md, init --with-skill, hook` → push → report.
