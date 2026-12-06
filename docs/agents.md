---
title: AI Agent Integration
order: 7
---

# AI Agent Integration

`md2site` is built for coding agents that write and maintain Markdown documentation. Every check produces machine-readable diagnostics (`file`, `line`, `code`, `suggestion`) so an agent can fix broken references in the same loop that wrote the docs.

## Option 1: Install the Bundled Agent Skill

Run once in your repository to install [SKILL.md](../src/md2site/skill/SKILL.md) into `.claude/skills/md2site/SKILL.md`:

```bash
md2site init docs --with-skill
```

Pass `--force` to update an existing `md2site.config.json` and `SKILL.md`.

## Option 2: `AGENTS.md` / `CLAUDE.md` Snippet

For projects or tools that do not load skills, copy this block into `AGENTS.md` or `CLAUDE.md`:

```markdown
## Documentation (`md2site`)
- Markdown files under `docs/` are the single source of truth; never hand-edit or commit `_site/`.
- After creating or editing any `.md` file, run `md2site check docs --json --suggest-patch`.
- Apply high-confidence link fixes with `md2site fix docs --write`, or inspect any code via `md2site explain <CODE>`.
- Run `md2site build docs` when finished (emits HTML, `llms.txt`, `llms-full.txt`, and stripped `<page>.md` copies).
- Prefer relative `.md` links (or clean links under `link_style: "auto"`) between doc pages and relative paths (`#L42`) to repo files.
```

## Option 3: Post-Edit Hook (`md2site hook`)

Add a `PostToolUse` command hook in `.claude/settings.json` so every `Edit`, `Write`, or `MultiEdit` on Markdown files under a docs folder automatically triggers `md2site check` + quiet rebuild:

```json
{
  "hooks": {
    "PostToolUse": [
      {
        "matcher": "Edit|Write|MultiEdit",
        "hooks": [
          {
            "type": "command",
            "command": "md2site hook"
          }
        ]
      }
    ]
  }
}
```

How `md2site hook` works:

1. Reads the hook JSON payload from `stdin` (`tool_input.file_path`, or top-level `file_path` / `path`).
2. Exits `0` silently for non-Markdown files, malformed JSON, or files outside a configured `docs` directory.
3. For Markdown files inside a docs project, runs `check` + quiet `build`:
   - Clean docs → prints nothing and exits `0`.
   - Diagnostics present → prints compact diagnostics (`→ did you mean ...`), high-confidence patch hints, and `md2site explain <CODE>` hints to `stderr`, and exits `2` so the agent sees and fixes them immediately.

> [!NOTE]
> The Claude Code `PostToolUse` schema (`hooks.PostToolUse[].matcher` supporting `|`-separated tool names `Edit|Write|MultiEdit`, `hooks[].type: "command"`, `tool_input.file_path` on `stdin`, and exit code `2` feeding `stderr` back to the model) was re-verified against the official Claude Code documentation at https://code.claude.com/docs/en/hooks (verified 2026-12-06).

## Option 4: Agent-Readable Outputs (`llms.txt`) & `md2site watch`

- Every `md2site build` emits `llms.txt` (nav-ordered index following `llmstxt.org`), optional `llms-full.txt` (`llms.full: "auto"` up to `max_full_bytes`), and clean front-matter-stripped `<page>.md` copies with links rewritten to `.md`. See [Configuration](./configuration.md) and [Diagnostics Reference](./diagnostics.md).
- For live browser previews while editing, leave `md2site watch docs --open` running in a terminal; the browser reloads via SSE after each edit.
