# Prompt 34 — `info` level, suppressions, baselines, and `md2site doctor`

**Goal:** make adoption on a large existing repo painless. Introduce the `info` diagnostic level, let users suppress known-unfixable warnings precisely, adopt a baseline ("fail only on *new* problems"), and add `md2site doctor`, which looks at a docs tree and recommends settings. Evidence: `mkdocs-material` keeps 86 `MD2S005` anchors produced by a build hook that no static tool can validate.
**Depends on:** 31–33. **Read first:** `AGENTS.md`, `00_V04_CONTEXT.md` (rule 5), `PRD_v0.4_delta.md` §3 (`ignore`, `baseline`), §4 (`MD2S022`), §6 (row 34); `diagnostics_catalog.py`, `docs/schema/check-output.schema.json`.
**Modules you own:** `diagnostics.py`, `diagnostics_catalog.py`, new `suppress.py`, new `baseline.py`, new `doctor.py`, `cli.py`, `explain.py`, `docs/schema/check-output.schema.json`, `skill/SKILL.md`.
**Time box:** ~3.5 h.

## Tasks
1. **`info` level.** Add to the collector, human formatter (shown only with `-v/--verbose`), JSON (`"level": "info"`, `summary.infos`), JSON Schema (additive enum), `--strict` and exit codes (**never** affected), `hook` (ignored). Migrate to `info`: `MD2S016`, `MD2S021`, the skipped-files notice from Prompt 31, `MD2S018` redirect/unverifiable variants (later). Keep `"version": 1`.
2. **Config suppressions (`ignore`):** entries `{ "code": "MD2S005", "file": "plugins/**", "target": "#config.*", "reason": "…" }`; `file`/`target` are globs (linear matcher), all optional except `code`; `reason` is required (warn `MD2S022` if missing). Matching diagnostics are **demoted to `info` with `suppressed: true`** (still visible in JSON so nothing is hidden silently). Unused entries → `MD2S022` info ("matches nothing").
3. **Inline suppressions:** `<!-- md2site-ignore MD2S002 -->` applies to the **next** block; `<!-- md2site-ignore-file MD2S005 -->` anywhere before the first heading applies to the whole file; `<!-- md2site-ignore-start MD2S002 -->`/`-end` bracket a region. Codes are a space-separated list or `*`. Ignored inside code spans/fences. Line mapping uses the diagnostic's original line. Unmatched `-start`/`-end` → `MD2S022`.
4. **Baselines:** `md2site check --update-baseline [FILE]` writes `md2site-baseline.json` (default path from config `baseline`): sorted entries keyed by `(code, file, target-or-message-hash)` with a count — **not** line numbers, so edits above a warning don't invalidate it. `md2site check --baseline [FILE]` (or config) demotes known entries to `info` with `baselined: true` (count-aware: three allowed, a fourth is new), exits 0 unless **new** warnings exist, prints "N new, M baselined". Stale entries → `MD2S022` info. `build --strict` honours the same baseline. Deterministic, byte-stable file; refuses to write outside the repo.
5. **`md2site doctor [PATH] [--json]`** (read-only, no network, deterministic, ≤ 3 s at 4,000 pages): prints
   - pages built, skipped files by extension, largest pages, front-matter issues;
   - **foreign-syntax tallies** (Liquid `{% %}`/`{{ site.|page. }}`, Hugo `{{< >}}`/`{{% %}}`, mdBook `{{#…}}`, JSX/MDX `import`/components, Docsify, MyST/Sphinx roles) with first example lines (Prompt 35 supplies the detectors; implement the aggregation + a plug-in registry now and register the detectors that already exist);
   - diagnostics by code with top 3 examples each;
   - **recommended config**, derived from evidence, e.g. "42 links start with `/docs/` → `url_prefix: "/docs"`", "33 links under `../std/` are missing → `link_map`", "`SUMMARY.md` found → `nav_from: "summary"`", "`mkdocs.yml` found → `nav_from: "mkdocs"`", "65 pages declare `permalink` → aliases are active", "89 `.mdx` files → `mdx: true`", "86 anchors under `plugins/` → consider an `ignore` entry (reason: generated at build time)";
   - a final summary line with the number of warnings that the recommendations are expected to resolve (computed by actually re-checking with the proposed config in memory, not by guessing).
   `--json` returns the same data (add a schema under `docs/schema/doctor-output.schema.json`).
6. **`explain`/catalog:** new codes `MD2S016`–`MD2S022` complete (cause, example, fix, level), docs table regenerated, SKILL.md cheat-sheet updated (still < ~120 lines), `hook` prints suppression hints ("silence with `<!-- md2site-ignore MD2S005 -->` if intentional").
7. **Docs:** `docs/diagnostics.md` (generated), `docs/adopting.md` (the doctor → config → baseline workflow using the Jekyll and mkdocs-material runs as worked examples), `docs/cli.md`, `docs/configuration.md`, `CHANGELOG.md`.

## Tests
- `info` plumbing: JSON schema validation (real outputs), exit codes unchanged, `--strict` ignores info, `hook` silent on info, human output hides info without `-v`.
- Suppression matrix: config globs, inline next-block/file/start-end forms, `*`, multiple codes, in-fence immunity, missing `reason`, unused entries (`MD2S022`), suppressed items visible in JSON with `suppressed: true`.
- Baseline: round-trip stability (write → read → identical), count-aware behaviour, line-shift immunity (insert 100 lines above → still baselined), renamed file → new, stale entry → `MD2S022`, deterministic bytes, refusal outside the repo.
- `doctor`: golden outputs on all eight v0.4 fixtures + the five corpora (recommendations must match the evidence in `findings/V03_VERIFICATION.md`); the "expected to resolve N warnings" figure equals the real post-config count (test by applying the recommendation).
- **Stress:** `diag_flood_100k` with baseline and suppressions enabled stays within budget and memory; 10,000 `ignore` entries match in linear time; Hypothesis: suppression never *removes* a diagnostic from JSON (only demotes) and never changes exit code when nothing matched.
- **Real-world:** run `doctor` on each corpus; commit recommended `[corpus.<name>.config]` blocks; re-run ratchet.

## Acceptance criteria
- [ ] `info` level end-to-end with schema updated, `"version": 1` unchanged, exit codes unchanged.
- [ ] Baseline demo on `mkdocs-material`: after `--update-baseline`, `check --baseline` exits 0; adding one broken link makes it exit 1 with exactly that one new warning (paste transcript).
- [ ] `doctor` output on the five corpora recommends the settings that Prompts 33/35/36 implement and its "will resolve" numbers are verified.
- [ ] Suppressions are never silent (JSON shows them).
- [ ] `ruff` + tests + stress quick + browser green; `md2site build docs --strict` clean.

## Out of scope
Auto-writing config files, interactive wizards, SARIF export (note in `docs/TODO.md` as a candidate).

## Commit / handoff
`feat(diag): info level`, `feat(diag): ignore, inline suppressions, baselines`, `feat(cli): doctor` → push → report (transcripts for baseline and doctor, schema diff).
