# Prompt 27 — Agent features: diagnostics catalog, `explain`, patch suggestions, `llms.txt`

**Goal:** make md2site the easiest docs tool for an AI agent to drive: self-describing diagnostics, safe auto-fix proposals, and machine-readable site outputs.
**Depends on:** 19–22 (26 for `site_url`). **Read first:** `AGENTS.md`, `00_V03_CONTEXT.md`, `PRD_v0.3_delta.md` §3 (`llms`), §4; `PRD v1.2` §6.4, §10.
**Modules you own:** new `diagnostics_catalog.py`, `explain.py`, `patches.py`, `llms.py`, `cli.py` (new subcommands/flags), `hook.py`, `skill/SKILL.md`, `docs/agents.md`.
**Time box:** ~3 h.

## Tasks
1. **Diagnostics catalog (single source of truth).** `diagnostics_catalog.py` defines, for every code `MD2S001`–`MD2S015`: title, level, cause, a minimal bad example, the usual fix, whether an auto-fix patch can exist, and the release it appeared in. Everything else derives from it: constants used by the collector, human formatting, `docs/` tables (generate the table into `docs/diagnostics.md` and **fail a test if the committed page is out of date**), the README table, and `SKILL.md`'s cheat-sheet. Never change an existing code's meaning.
2. **`md2site explain CODE`:** prints the catalog entry (title, cause, example, fix) to stdout; `--json` for structured output; unknown code → exit 2 with the list of valid codes. Also `md2site explain --list`.
3. **JSON compatibility promise:** `check --json` / `build --json` keep `"version": 1` and only **add** fields (e.g. `patches`, `fixable`). Write the schema to `docs/schema/check-output.schema.json` (JSON Schema draft 2020-12) and a test that validates real outputs (from fixtures) against it using a tiny in-repo validator or `jsonschema` if already a dev dependency (otherwise a handwritten structural check — do not add a runtime dependency).
4. **`md2site check --suggest-patch`:** for diagnostics with a **single high-confidence** suggestion (MD2S001/002/005/006 where the nearest candidate scores ≥ 0.8 and is unique), produce a unified diff that edits the exact link destination on the diagnostic's line (locate the original destination text on that line; if it isn't found exactly once, skip — never guess). Output the diff to stdout (human mode) or in `patches: [{file, diff, code, line}]` (JSON). Skip anything inside code fences. Never emits a patch for ambiguous (`MD2S003`) or low-confidence cases.
5. **`md2site fix [--write]` (SHOULD):** applies the same patches. Default is a dry run that prints the diff. `--write` refuses if the git working tree has uncommitted changes in the touched files unless `--force`; only touches files inside `docs_dir`; reports exactly what changed; re-runs `check` afterwards and prints the remaining diagnostics. Writes are atomic and preserve line endings/BOM.
6. **`llms.txt` / `llms-full.txt`** (`llms` config):
   - `llms.txt` follows the llmstxt.org shape: `# {site_title}`, `> {site description}`, then sections (top-level nav folders) with `- [Title](url): description` entries in nav order. `url` = absolute (`site_url` + path) when `site_url` is set, otherwise relative; links point at **Markdown copies** `<page>.md` that the build also emits (source with front matter stripped and links rewritten to the `.md` copies) so agents can read clean Markdown.
   - `llms-full.txt`: concatenation of all pages (`# Title`, `Source: <url>`, body) in nav order. `llms.full`: `"auto"` (emit only if the total ≤ `llms.max_full_bytes`, default 2,000,000), `true`, `false`.
   - Excluded: drafts, `hidden` pages, synthetic directory indexes, front matter `llms: false`. Deterministic bytes. Copy only the files needed; register everything in the stale-file manifest.
   - Respect `llms.enabled: false`.
7. **Hook and skill refresh:**
   - `md2site hook` additionally prints the diagnostic's `suggestion`/patch hint in its stderr report and mentions `md2site explain <code>`; behaviour and exit codes unchanged (0 silent when clean/irrelevant, 2 + stderr on problems).
   - Update `skill/SKILL.md` (still under ~120 lines): new commands (`explain`, `check --suggest-patch`, `fix`), the clean-link rules from Prompt 19, new syntaxes (admonitions, tabs, math, `{#id}`), codes `MD2S012–015` in the cheat-sheet (generated from the catalog), the `llms.txt` outputs. Update `docs/agents.md` (and re-verify the hook configuration against the agent's current official docs; state the URL checked).
8. **Docs:** `docs/diagnostics.md` (generated), `docs/cli.md`, `docs/configuration.md` (`llms`), `CHANGELOG.md`.

## Tests
- Catalog completeness: every code used anywhere in `src/` appears in the catalog; docs page in sync; `explain` for every code (human + JSON); unknown code exit 2.
- Patch engine: seeded `site_broken`/`vitepress_links` cases — typo'd links get correct diffs; the patch applies cleanly (`git apply --check` or in-process apply) and a re-run of `check` shows those diagnostics gone; idempotent (second run proposes nothing); ambiguous/low-confidence/unique-text-not-found/in-fence cases produce **no** patch; CRLF/BOM files preserved byte-for-byte outside the edited span; `--write` refuses on a dirty tree without `--force`; files outside `docs_dir` never touched.
- `llms.txt`: structure per spec (first line `# `, blockquote summary, `##` sections, link syntax), URL modes (absolute with/without path prefix, relative), every linked `.md` copy exists, excluded pages absent, `full: auto` threshold switch, deterministic bytes, front-matter stripping, link rewriting inside copies. Manifest `llms` case now passes (register `llms`).
- **Hypothesis/stress:** patch engine property — applying proposed patches never increases the number of diagnostics and never changes anything outside link destinations; stress `diagnostics flood` (100k warnings) with `--suggest-patch` stays within budget (patch generation capped; document the cap).

## Acceptance criteria
- [ ] `md2site explain MD2S005` and `--list` work; catalog is the only place codes are defined (grep proves it).
- [ ] On `site_broken`: `check --suggest-patch` emits correct diffs for the fixable seeds and none for the rest; `fix --write` + re-check demonstrates the loop (paste the transcript).
- [ ] `llms.txt` and `llms-full.txt` generated for the repo's own docs; sizes reported; `md2site build docs --strict` clean.
- [ ] JSON schema file exists and validates real output; `"version": 1` unchanged; existing hook tests pass untouched.
- [ ] Features `llms` registered; `ruff` + tests + stress quick green.

## Out of scope
MCP server, remote services, automatic fixes for anything other than link destinations, editing non-Markdown files.

## Commit / handoff
`feat(agent): diagnostics catalog and explain`, `feat(agent): suggest-patch and fix`, `feat(llms): llms.txt outputs`, `docs: skill and agents refresh` → push → report (transcript of the fix loop, sizes of llms files).
