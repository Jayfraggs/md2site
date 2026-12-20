---
name: md2site
description: "Use when creating or editing Markdown files in a repository that contains md2site.config.json or a docs/ directory, or when the user asks to check, fix, build, or preview documentation as static HTML."
---

# md2site Agent Skill

Keep Markdown as the single source of truth, catch broken references early, and emit an offline `file://`-ready HTML site plus clean `llms.txt` / `llms-full.txt` outputs for agents.

## Agent Loop

1. Scaffold new pages with `md2site new <type> <path>` (see [RECIPES.md](./RECIPES.md) for shapes and component syntax) and edit `.md`/`.html` files under `docs/` (never hand-edit or commit `_site/`).
2. Run `md2site check --json --suggest-patch` (or `md2site fix` to preview diffs).
3. Apply safe link fixes with `md2site fix --write`, or inspect any code via `md2site explain <CODE>`.
4. Run `md2site build` (emits HTML, `llms.txt`, optional `llms-full.txt`, and stripped `<page>.md` copies).

## Writing Docs & Supported Syntax

- **Shapes & components:** Run `md2site new --list --json` and `md2site components --json` or read [RECIPES.md](./RECIPES.md).
- **Links:** Prefer relative `.md` links (`./setup.md#install`). Clean links (`/guide/quick-start`, `.html`, `/guide/`) also resolve under default `"link_style": "auto"`; qualify ambiguous `foo.md` vs `foo/index.md` cleanly.
- **Wikilinks & files:** `[[Note]]`, `[[Note#Heading|Label]]`, `![[img.png]]`; link repo files relatively (`../src/app.py#L42`).
- **Blocks & math:** Callouts (`> [!NOTE]`, `!!! note`, `??? tip`, `::: warning`), tabs (`=== "Label"`), TeX math (`$...$`, `$$...$$`, ```` ```math ````), heading IDs (`## Setup {#cfg}`), `[TOC]`, code meta (`title="x" {1-3} showLineNumbers`).
- **Front matter:** `title`, `description`, `lang`, `order`, `hidden`, `draft`, `noindex`, `llms`, `aliases`, `tags`, `date`/`updated`, `image`, `canonical`.

## Diagnostics Cheat-Sheet

| Code | Meaning | Usual fix |
|---|---|---|
| `MD2S001` | Broken Markdown link | Update the link destination to an existing page (check `suggestion`), or create the missing Markdown file. |
| `MD2S002` | Broken file or asset link | Correct the relative file/asset path (check `suggestion`) or add the missing file. |
| `MD2S003` | Ambiguous wikilink | Qualify the wikilink with its folder path (for example `[[guide/Overview]]`). |
| `MD2S004` | Unresolved wikilink | Create the target page or asset, or correct the wikilink spelling. |
| `MD2S005` | Broken heading anchor | Match the target heading's generated slug or explicit `{#id}` (check `suggestion`). |
| `MD2S006` | Filename case mismatch | Match the exact filename and directory casing on disk (check `suggestion`). |
| `MD2S007` | Target escapes repo_root | Keep relative links inside `repo_root`, or configure `repo_root` or an `https://` URL. |
| `MD2S008` | Output path collision | Rename or remove one of the colliding files so every output path is unique. |
| `MD2S009` | Invalid front matter or UTF-8 | Fix the YAML front-matter delimiters/subset syntax (`key: value`, lists) and UTF-8 encoding. |
| `MD2S010` | Remote URL missing for source links | Set `remote_repo_url` in `md2site.config.json`, or switch `source_link_mode` to `relative`. |
| `MD2S011` | Cross-filesystem repo link fallback | Pass `--mode remote` with `remote_repo_url` set, or keep `output_dir` on the same drive. |
| `MD2S012` | Ambiguous clean link | Link explicitly to `./guide.md` or `./guide/` to remove ambiguity. |
| `MD2S013` | Duplicate explicit heading ID | Assign a distinct `{#id}` to each heading on the page. |
| `MD2S014` | Math expression exceeds max_length | Split or shorten the expression, or increase `math.max_length` in config. |
| `MD2S015` | Unterminated container or nesting limit | Add a closing `:::` line for every opened container and keep nesting bounded. |
| `MD2S016` | Skipped non-Markdown files | Convert files to `.md` or add them to `exclude` if intentionally omitted. |
| `MD2S017` | Include error | Fix the include path, line range, or `ANCHOR:` name, keep includes inside allowed roots, and break cycles or raise `includes.max_depth` / `includes.max_bytes`. |
| `MD2S018` | External link problem | Update the URL (check `suggestion` for permanent redirects; safe ones are applied by `md2site fix --external --write`), remove the link, or add it to `external_check.ignore`. |
| `MD2S019` | Alias or redirect collision | Assign unique alias/permalink values or remove colliding `redirect_from` entries. |
| `MD2S020` | Navigation-import entry not found | Update the target path in your navigation file (check `suggestion`), create the missing Markdown page, or remove the stale nav entry. |
| `MD2S021` | Dropped disallowed attribute or raw HTML | Remove unsafe attributes/elements, add safe attribute names to `attr_allowlist`, or switch `html_policy` if raw HTML is intentionally trusted. |
| `MD2S022` | Stale or invalid suppression / baseline | Remove stale `ignore` entries, add a non-empty `reason`, pair `-start`/`-end` comments, or run `md2site check --update-baseline` to refresh the baseline. |
| `MD2S023` | Remote resource reference | Vendor or copy the resource into `docs/` and reference it with a relative path. |
| `MD2S024` | Chart configuration or data error | Use a supported chart type (`bar`, `hbar`, `line`, `sparkline`) with valid numeric data. |
| `MD2S025` | Component misuse | Match the component's documented Markdown structure (see `md2site components`). |
| `MD2S026` | Stale page | Review and refresh the page content, then update `generated_at`. |
| `MD2S027` | HTML asset or skipped artifact | Add the path to `artifacts.paths` or `<meta name="md2site:artifact" content="true">`. |
| `MD2S028` | Low theme token contrast | Use the suggested passing colour from the diagnostic message, or adjust `design_system.contrast_policy` (`off` / `info` / `warn`). |
| `MD2S029` | Widget error | Fix the fence attributes and keep the widget body an HTML fragment within `widgets.max_source_kb`; use an HTML artifact page for full documents. |
| `MD2S030` | Interactive feature disabled or advisory | Use the `md2site` widget SDK (`setState`/`export`) instead of storage/network APIs, or enable `html_policy: allow` if widgets are intentionally trusted. |
| `MD2S031` | Deprecated configuration key or value | Replace the deprecated key or value with the replacement named in the diagnostic. |

## Commands

- `md2site init [PATH] [--with-skill]` — scaffold config, `custom.css`, `.gitignore`, and optional `SKILL.md` + `RECIPES.md`
- `md2site new <TYPE> <PATH> [--title T] [--sources a,b] [--prompt TEXT]` — create a page from a template (`--list [--json]`)
- `md2site components [NAME] [--examples] [--json]` — inspect component syntax, contracts, and template usage
- `md2site check [PATH] [--json] [--suggest-patch] [--external [--refresh] [--allow-private]]` — validate links/references/components and propose unified diffs
- `md2site fix [PATH] [--write] [--force] [--external]` — dry-run or apply high-confidence link fixes (including safe same-domain/HTTPS-upgrade 301/308 redirects) cleanly and re-check
- `md2site explain <CODE|--list> [--json]` — print catalog explanation, example, and fix for any code
- `md2site build [PATH] [--strict] [--drafts]` — emit HTML + `llms.txt` / `llms-full.txt` / stripped `.md` copies
- `md2site watch [PATH] [--open]` — serve locally with SSE live reload; `md2site hook` — post-edit validator
