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
- After creating or editing any `.md` file, run `md2site check docs --json` and fix every diagnostic (`MD2S001`–`MD2S010`) using the reported `file`, `line`, and `suggestion`.
- Run `md2site build docs` when finished so local `_site/` stays up to date.
- Use relative `.md` links between doc pages and relative paths (with `#L42`) to repo source files.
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
   - Diagnostics present → prints compact diagnostics to `stderr` and exits `2` so the agent receives the errors immediately and can fix them.

> [!NOTE]
> The Claude Code `PostToolUse` schema (`hooks.PostToolUse[].matcher`, `hooks[].type: "command"`, `tool_input.file_path` on `stdin`, and exit code `2` feeding `stderr` back to the model) was verified against the official Claude Code documentation at https://code.claude.com/docs/en/hooks-guide and https://code.claude.com/docs/en/hooks (verified 2026-12-05).

## Option 4: Leave `md2site watch` Running

If you prefer live browser previews while editing, leave the watcher running in a terminal:

```bash
md2site watch docs --open
```

The browser reloads automatically via SSE after each edit and diagnostics are reprinted in the terminal.
