# Prompt 29 — Release `v0.3.0` and final audit

**Goal:** prove the whole release against the PRD delta, the stress suite and real-world corpora; sync docs; publish; give a clear GO / NO-GO.
**Depends on:** 19–28. **Read first:** `AGENTS.md`, `00_V03_CONTEXT.md`, `PRD_v0.3_delta.md` (all), `docs/decisions.md`, `docs/TODO.md`, `tests/stress/README.md`.
**Time box:** ~3 h. You are a skeptical reviewer, not the author: no row is "done" without evidence you executed in this session.

## Tasks
1. **Traceability matrix → `docs/AUDIT-0.3.md`.** One row per requirement in `PRD_v0.3_delta.md` §3–§9 (each config key, diagnostic, markup contract, budget, success criterion): requirement · status (`done` / `partial` / `missing` / `deviated`) · evidence (command + trimmed output, test name, or file:line). Deviations need a pointer to `docs/decisions.md`.
2. **Run everything, record numbers:**
   - Default `pytest -q`, `ruff check .`, `ruff format --check .`, `md2site build docs --strict`.
   - `pytest -m stress --stress-profile full` (note the machine specs). Paste the budget table (case · measured · budget · status). Any case within 20 % of its budget is listed under *risks*.
   - `pytest -m realworld` against both pinned corpora; paste warnings per code and `syntax_leak` before (from `findings/PREPACK_FINDINGS.md`) and after. Success criteria §9.1–9.2 must be met or explained.
   - Hypothesis `nightly` profile at least once (≥ 2,000 examples per property); paste seeds/results.
   - Browser smoke on Chromium (and Firefox/WebKit if available).
3. **Fresh-environment verification:** fresh clone → fresh venv → install from the **built wheel** (not editable) → run: `md2site --version`, zero-config build of a tiny folder, build + `check --json` + `--suggest-patch` on `fixtures/vitepress_links`, `watch` edit→reload via a scripted HTTP/SSE client, `explain MD2S012`. Check wheel contents: templates, static, vendored Mermaid **and** KaTeX, `THIRD_PARTY_LICENSES.md`, skill; report wheel size delta vs 0.2.0.
4. **Adversarial pass (new surface only):** math/tabs/containers/admonitions/`{#id}`/emoji/linkify with hostile input beyond the stress catalog (nested mixes, malformed front matter combined with new syntax, extreme Unicode: RTL, ZWJ emoji, combining marks, NUL, lone surrogates in names); `site_url` weirdness (query string, port, userinfo, trailing spaces); `nav_mode: windowed` with a flat 10,000-page directory; `llms` with 20 MB of docs; `fix --write` on read-only files, CRLF files, and files without a trailing newline. Log each result (pass / bug found / fixed). Fix P0/P1 with regression tests; log P2 in `docs/TODO.md`.
5. **Docs sync:** README (features, install, config table, link-resolution table incl. clean links, diagnostics table generated from the catalog, new syntax, stress testing, agent features), `docs/` pages updated or created (`markdown-extensions`, `publishing`, `reading-features`, `diagnostics`, `stress-testing`, `architecture`), every config key appears in `docs/configuration.md` with its default (write a test that diffs the schema keys against the page). Add a **Migration notes** section to the changelog: `link_style` default `auto` (previously-broken extensionless links now resolve — no action needed; use `strict` for the old behaviour), GitHub-alert markup gained `data-callout`, `llms.txt`/`.nojekyll` now emitted by default, windowed nav above 150 pages, small sites otherwise byte-identical.
6. **Version and release:** bump to `0.3.0`; `CHANGELOG.md` `## [0.3.0]` with real features, fixes (cite the measured improvements: 4,000 pages 67 s → X s; 465 KB → Y KB per page; `vuejs/docs` 754 → Z warnings), known limitations. Release via the existing workflow only when CI **and** the nightly-equivalent stress run are green: tag `v0.3.0`, GitHub Release with wheel + sdist, PyPI via Trusted Publishing (`md2site-cli`). Verify `pipx install md2site-cli==0.3.0` and `uvx --from md2site-cli md2site --version` in clean environments afterwards.
7. **Repo hygiene:** no `_site/`, `.venv/`, caches or generated corpora committed; `git grep -nE '/Users/|/home/|C:\\\\Users'` clean; no new runtime dependency beyond the allowed list (print `pip show md2site-cli` requires); the ~6 MB demo video in `docs/assets/`: propose moving it to a GitHub Release asset (and linking from README), **do not rewrite history or force-push** — list it under "needs Jay".
8. **Manual `file://` checklist** (needs a real browser; run on a built `docs/_site` and on the `mkdocs_syntax` fixture build; Chromium + Firefox): sidebar (full and windowed on a big synthetic site), theme toggle without flash, search (single and sharded), Mermaid + theme re-render, **math renders (MathML) in light and dark**, **tabs mouse + keyboard + no-JS**, admonitions/containers/collapsibles, copy button without line numbers, code titles/highlights, `[TOC]`, backlinks, lightbox, mobile 375 px, print preview, Network tab shows zero external requests. Paste results.

## Deliverable
`docs/AUDIT-0.3.md` (matrix, stress and real-world tables, adversarial log, risks) and a final message with: **GO / NO-GO**; top 3 risks (or blockers); the 5-minute smoke-test commands for the owner; ranked list of the next 5 improvements for v0.4 (draw from `docs/TODO.md`: e.g. `--jobs`, `htmlAndMathml`, `// [!code]` markers, versioned docs, i18n, RTL layout polish).

## Acceptance criteria
- [ ] Every PRD-delta requirement has evidence in the audit; no unexplained `missing`/`partial`.
- [ ] `full` stress profile green within budgets; real-world ratchets only went down; Hypothesis nightly clean.
- [ ] Wheel install in a fresh venv passes the verification list; wheel contains KaTeX and Mermaid and licenses.
- [ ] Tag `v0.3.0` pushed, GitHub Release attached, PyPI install verified (or the report states exactly what remains for Jay).
- [ ] Migration notes present; docs build clean under `--strict`.

## Out of scope
New features. Refactors that aren't needed for a fix.

## Commit / handoff
`docs: v0.3 audit`, `chore(release): 0.3.0` (+ any `fix:` commits) → push (+ tag) → final report.
