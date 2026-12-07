# Prompt 44 — Release `v0.4.0` and final audit

**Goal:** prove v0.4 against the PRD delta, the stress suite, the browser suite, and the real-world corpora; fix repository hygiene; publish; give a clear GO / NO-GO.
**Depends on:** 30–43 (whatever shipped; cut per `PRD_v0.4_delta.md §6`). **Read first:** `AGENTS.md`, `00_V04_CONTEXT.md`, `PRD_v0.4_delta.md` (all), `docs/decisions.md`, `docs/TODO.md`, `docs/AUDIT-0.3.md` (compare structure).
**Time box:** ~4 h. You are a skeptical reviewer: **no row is "done" without evidence you executed in this session.** Do not reuse numbers from earlier reports.

## Tasks
1. **Traceability matrix → `docs/AUDIT-0.4.md`.** One row per requirement in `PRD_v0.4_delta.md` §3–§9: every config key, diagnostic, contract, budget, success criterion, and every item in the v0.3 `docs/TODO.md` that was carried over. Columns: requirement · status (`done` / `partial` / `missing` / `deviated` / `cut`) · evidence (command + trimmed output, test id, or file:line). Cut items must be listed with the reason and moved to `docs/TODO.md`.
2. **Run everything, record numbers (state machine specs and `machine_factor`):**
   - default `pytest -q`, `ruff check .`, `ruff format --check .`, `md2site build docs --strict`;
   - `pytest -m stress --stress-profile full` — paste the effective-budget table with headroom %; **every case ≥ 20 % headroom** (PRD §7) or an explained exception;
   - Hypothesis `nightly` profile (≥ 2,000 examples/property, plus the cache stateful test at 500 sequences) — paste seeds and results;
   - `pytest -m realworld` for **all nine corpora** — paste warnings per code, `syntax_leak` buckets and skipped-file counts versus the v0.3 baselines; PRD §9.2 targets met or explained;
   - `pytest -m browser` on **Chromium, Firefox and WebKit**; axe: zero serious/critical; attach artifact names;
   - the relevance suite metrics and latency numbers (Prompt 40) and the external-link outcome matrix (Prompt 39).
3. **Fresh-environment verification:** fresh clone → fresh venv → install the **built wheel** (not editable). Run: `md2site --version`; zero-config build of a tiny folder; `doctor` on each fixture; `check --baseline` demo; `check --external` against a local server; `bundle` + open it in Chromium via Playwright; `build` twice (second is a warm no-op) and compare `tree_hash` to `--no-cache`; `explain MD2S017`; `watch` edit→reload via a scripted SSE client. Check wheel contents (templates, static incl. Mermaid and KaTeX, licenses, skill, **no** test assets such as axe), wheel size delta vs 0.3.0, and `pip show md2site-cli` requires (still exactly five). `pip install "md2site-cli[yaml]"` works and the differential front-matter test passes there.
4. **Adversarial pass on the new surface:** includes/embeds pointing at `/etc/passwd`, symlink escapes, include bombs; MDX with 1 MB single-line JSX and unbalanced tags; attribute-list injection; nav files with cycles/huge size; redirect-stub path traversal (`redirect_from: ../../x`); alias collision storms; baseline files edited by hand (invalid JSON, wrong types, huge); cache directory replaced by a file/symlink; `--external` with redirect chains into private space and `user:pass@` URLs; bundle of a tree containing 100 MB of images; collections with malformed dates and `SOURCE_DATE_EPOCH` set/unset; sanitizer vectors you invent now (add ≥ 10 new ones to the suite). Log each (pass / bug found / fixed); fix P0/P1 with regression tests; log P2s in `docs/TODO.md`.
5. **Zero-silent-behaviour audit (new principle 10):** grep the scanner, resolver, includes, MDX, nav import, and sanitizer for every `continue`, `pass`, `except …: pass`, and "return ''": each must either report a diagnostic or have a comment justifying silence. List them in the audit with the decision.
6. **Docs sync:** README (features, install incl. optional extras, config table, diagnostics table generated from the catalog, adopting-on-an-existing-repo walkthrough, security model, stress/browser testing), every `docs/` page created or changed in v0.4 listed in the nav, every config key in `docs/configuration.md` with default (keep the test that diffs schema keys against the page). `CHANGELOG.md` `## [0.4.0]` with real features, fixes (cite measured numbers: Jekyll warnings 66 → X, rust-book 707 literal directives → 0, docusaurus pages 0 → 89, mkdocs-material front-matter warnings 13 → 0, flat-directory largest page 437 KB → Y, warm rebuild Z ms), **Migration notes** (new defaults that change output: `link_style` already `auto`; schemes/query-only link fixes may change hrefs; `.mdx` now scanned; `info` level in JSON; sites above the pagination threshold gain index pages; everything else opt-in), and **Known limitations**.
7. **Repository hygiene.**
   - **sdist:** exclude `docs/assets/*.mp4` and other large media from the sdist via the build config (`[tool.hatch.build.targets.sdist] exclude`), keep tests/fixtures; report sdist and wheel sizes (v0.3: 9.1 MB sdist, 1.83 MB wheel).
   - **Demo video:** propose moving it to a GitHub Release asset and linking it from the README — **do not rewrite history or force-push; list it under "needs Jay"** with the exact `git filter-repo` command for him to run if he wants the history slimmed.
   - **Commit messages:** verify no commit in the v0.4 range is mangled (`git log --format=%s v0.3.0..HEAD | grep -E '\$\$|[0-9]{5,}'` returns nothing relevant).
   - No `_site/`, caches, `.hypothesis/`, generated corpora, browser traces or `tests/vendor` assets in the wheel; `git grep -nE '/Users/|/home/|C:\\\\Users'` clean outside intentional examples; license files for every vendored asset (Mermaid, KaTeX, axe-core).
8. **Release:** bump to `0.4.0`; tag only when `ci`, `browser`, `stress` (nightly-equivalent run) and `pages` are green on the release commit; GitHub Release with wheel + sdist; PyPI via the existing Trusted-Publishing workflow; then verify `pipx install md2site-cli==0.4.0`, `uvx --from md2site-cli md2site --version`, and `pipx install "md2site-cli[yaml]==0.4.0"` in clean environments.
9. **Manual `file://` checklist** (a human with a real browser — Chromium and Firefox): everything in the v0.3 checklist **plus** bundle (open, navigate, search, print preview of all sections), paginated directory indexes, imported navigation, tabs from MDX, math in dark mode, lightbox, `Did you mean` search, redirect stub opens and forwards, dark/light screenshots from the axe run. Paste results or mark "needs Jay".

## Deliverable
`docs/AUDIT-0.4.md` (matrix, the five tables above, adversarial log, silence audit, risks) and a final message with: **GO / NO-GO**; the top 3 risks (or blockers); the 5-minute smoke-test commands for the owner; the "needs Jay" list; and a ranked list of the next five improvements for v0.5 (draw from `docs/TODO.md` and the audit — expected candidates: versioned docs, i18n routing, `htmlAndMathml` KaTeX, `// [!code]` markers, Docusaurus `sidebars.js` import, SARIF export, synonym files for search).

## Acceptance criteria
- [ ] Every PRD-delta requirement has evidence or an explained cut; no unexplained `missing`/`partial`.
- [ ] Full stress profile ≥ 20 % headroom everywhere; Hypothesis (incl. cache equivalence) clean; 9 corpora ratchets only decreased and PRD §9.2 met or explained.
- [ ] Browser suite green on three engines; axe zero serious/critical.
- [ ] Fresh wheel install passes the verification list; sdist no longer carries the video; five runtime dependencies.
- [ ] Tag `v0.4.0` pushed, Release attached, PyPI install verified (or the report states exactly what remains for Jay).

## Out of scope
New features; refactors not needed for a fix; rewriting git history.

## Commit / handoff
`docs: v0.4 audit`, `chore(release): 0.4.0` (+ any `fix:` commits) → push (+ tag) via `git commit -F` → final report.
