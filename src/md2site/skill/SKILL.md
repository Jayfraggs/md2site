---
name: md2site
description: "Use when creating or editing Markdown files in a repository that contains md2site.config.json or a docs/ directory, or when the user asks to check, build, or preview documentation as static HTML."
---

# md2site Agent Skill

Use `md2site` to keep Markdown as the single source of truth, catch broken
references immediately, and emit an offline `file://`-ready HTML site.

## Workflow

1. Create or edit `.md` / `.markdown` source files (never hand-edit `_site/`).
2. Run `md2site check --json` (or `md2site check <docs_dir> --json`).
3. Fix every reported diagnostic using `file`, `line`, `code`, and `suggestion`.
4. Run `md2site build` to regenerate `_site/`.
5. Never commit `_site/` (keep it in `.gitignore`).

## Writing Link-Safe Docs

- **Page links:** use relative `.md` links (`[Setup](./setup.md#install)`, `[API](../api/tools.md)`).
- **Wikilinks:** use `[[Note]]`, `[[Note#Heading|Label]]`, or `![[img.png]]` only if the repo already uses wikilinks.
- **Repo source files:** link with relative paths and optional line refs (`[server](../src/server.py#L42)` or `:42`).
- **Images & assets:** store next to the doc or under `docs/assets/`; reference with relative paths.
- **Diagrams & alerts:** use fenced ```` ```mermaid ```` blocks and GitHub alerts (`> [!NOTE]`, `> [!TIP]`, `> [!IMPORTANT]`, `> [!WARNING]`, `> [!CAUTION]`).
- **Front matter:** optional YAML subset keys `title`, `order`, `hidden`, `draft`, `aliases`, `tags`, `search`.

## Diagnostics Cheat-Sheet

| Code | Meaning | Usual fix |
|---|---|---|
| `MD2S001` | Broken Markdown link | Fix relative `.md` path (check `suggestion`) |
| `MD2S002` | Broken file/asset link | Fix asset/source path or add missing file |
| `MD2S003` | Ambiguous wikilink | Qualify with folder path (`[[folder/Note]]`) |
| `MD2S004` | Unresolved wikilink | Create target note or fix spelling/alias |
| `MD2S005` | Broken `#anchor` | Match heading slug (check `suggestion`) |
| `MD2S006` | Case mismatch | Match exact filename casing on disk |
| `MD2S007` | Target escapes `repo_root` | Keep links inside repo or set `repo_root` |
| `MD2S008` | Output path collision | Rename colliding file or `index.md`/`README.md` |
| `MD2S009` | Bad front matter / UTF-8 | Fix YAML subset syntax (`key: value`, lists) |
| `MD2S010` | Missing `remote_repo_url` | Set `remote_repo_url` or use `relative` mode |

## Commands

- `md2site init [PATH] [--with-skill]` — create config, `custom.css`, `_site/`, `.gitignore` entry
- `md2site check [PATH] --json` — validate all links and anchors without writing files
- `md2site build [PATH] [--strict] [--drafts]` — build static HTML site into `_site/`
- `md2site watch [PATH] [--open]` — serve locally with live reload on edits
- `md2site hook` — post-edit agent hook reading JSON on stdin (exit `2` + stderr on diagnostics)
- Zero-install (once published): `uvx --from md2site-cli md2site check --json`
