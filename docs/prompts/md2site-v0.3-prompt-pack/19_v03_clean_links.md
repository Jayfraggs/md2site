# Prompt 19 — Clean links: extensionless, `.html`, dotted names, trailing slashes

**Goal:** make link resolution match how real docs are written (VitePress, Docusaurus, MkDocs, Next) so `MD2S001` means *a real broken link*. v0.2 on `vuejs/docs` raised 754 warnings, ~600 of them false positives.
**Depends on:** v0.2 `main`. **Read first:** `AGENTS.md`, `00_V03_CONTEXT.md`, `PRD_v0.3_delta.md` §3 (`link_style`), §4 (`MD2S012`), §9.1; `findings/PREPACK_FINDINGS.md` §3.
**Modules you own:** `links.py` (page/asset resolution only), `paths.py`, `config.py` (new key), `diagnostics.py` (new code), `tests/test_fixture_manifests.py`, `tests/implemented_features.txt`.
**Time box:** ~2 h.

## Context
`[x](/guide/quick-start)`, `[x](./team)`, `[x](/guide/tooling.html#anchor)`, `[x](/api/v1.2)` and `[x](/guide/)` are valid in every major docs framework. md2site only resolves explicit `.md` today, and its own `suggestion` field already names the right file in each case.

## Tasks
1. **Install the regression corpora.**
   - Copy `fixtures/vitepress_links/` and `fixtures/mkdocs_syntax/` from this pack into `tests/fixtures/` **verbatim** (including `expected.json`).
   - Port `fixtures/run_manifest.py` into `tests/test_fixture_manifests.py` (parametrize per case, keep the manifest format and semantics; build in-process via `main([...])` or via `python -m md2site`, whichever keeps the suite fast — one build per group, not per case). Cases whose `feature` is not in `tests/implemented_features.txt` are **skipped**; `tier: could` failures are reported as warnings.
   - Create `tests/implemented_features.txt` (comment header + one feature per line). You will add `clean_links` at the end.
2. **`link_style` config** (`"auto"` default, `"strict"`): validate in `config.py` with a clear error; document in `docs/configuration.md`. `strict` must reproduce v0.2 behaviour exactly (existing goldens/tests unchanged).
3. **Resolution algorithm (`auto`)** for a *local page-ish* href. Work on the decoded path (strip `?query` and `#fragment`, keep them for re-attachment). `/x` is relative to the docs root; `./`, `../` relative to the source page. Apply in order, first hit wins:
   1. **Exact file** exists → existing behaviour (page / doc asset / repo file). *Extensionless assets such as `LICENSE` therefore win over `.md` probing.*
   2. Ends with `.html`/`.htm` → look up a page whose **output path** equals that path (`foo.html` → `foo.md`, `dir/index.html` → `dir/index.md` or `README.md`).
   3. Ends with `/` or names a directory → that directory's index page (`index.md`, else `README.md`). No index → `MD2S001` with message "directory has no index page".
   4. **Extensionless probe** (also when the last segment contains a dot, e.g. `v1.2`): `P.md`, `P.markdown`, `P/index.md`, `P/README.md`, in that order. If **both** `P.md` and `P/index.md` exist, pick `P.md` and emit `MD2S012` (once per source page + target).
   5. Otherwise broken: `MD2S001` (**not** `MD2S002`, even for `.html` targets that name a missing page) with `suggestion` computed as before.
   - Output hrefs keep the v0.2 rules: relative, explicit `…/index.html` for directories (never a trailing `/`, never a leading `/`), `?query` preserved, fragment validated against the target's heading ids (`MD2S005`), case mismatch → `MD2S006` but still resolved.
   - Links inside code spans/fences/HTML blocks remain untouched. External URLs, `mailto:`, `tel:`, `//host/…`, `javascript:` and `data:` are never treated as local.
4. **Performance rule (important — Prompt 22 depends on it):** resolve via **precomputed dicts built once per build** (`by_out_path`, `by_clean_path`, directory-index map, `exists` set from the scan). No per-link filesystem probing, no per-link scans over all pages.
5. **Diagnostics:** add `MD2S012` to the constants/formatters/JSON/docs table. The suggestion for a failed clean link should be the nearest **page path** (keep v0.2 format).
6. **Docs:** rewrite the relevant sections of `docs/link-resolution.md` (table row per link style, the resolution order above, `link_style`, `MD2S012`), update `docs/cli.md`/README tables if they list codes, add `CHANGELOG.md` entries under `## [Unreleased]`.
7. **Real-world measurement (report only, no new test yet):** shallow-clone `vuejs/docs` at `f66b5825d64a722ea6abc6eaae9974aa09c0c109`, run `md2site check src --json` before/after, and paste the per-code counts in the report. Prompt 21 turns this into a ratchet test.

## Tests
- The `vitepress_links` manifest: **all cases pass** for both groups (`auto`, `strict`).
- Unit table (≥ 40 rows) for the resolver with an in-memory file set: every step above, plus: uppercase mismatch, percent-encoded names, spaces via `<…>` destinations, `//cdn/x`, `javascript:`, `data:`, empty `()`, `#` only, `..` escaping the docs root into the repo (must still use the repo-file path), `index`/`README` precedence, `.htm`, `foo.md` + `foo/` directory, deep `../../` chains, Windows-style backslashes in the href (treated as literal, not separators), trailing-dot names.
- Idempotence and determinism tests from earlier prompts still pass; goldens unchanged for `strict` and for `auto` on pages without clean links.
- Add a micro-benchmark test: 10,000 clean links over a 2,000-page index resolve in < 0.5 s (hot path must be dict lookups).

## Acceptance criteria
- [ ] `python fixtures/run_manifest.py tests/fixtures/vitepress_links` (or the pytest port) → all PASS.
- [ ] On pinned `vuejs/docs`: `MD2S001` falls by ≥ 90 % versus 577. If more than 58 remain, categorize every cluster in the report (genuine broken link vs. unsupported VitePress feature) with at least three concrete examples each.
- [ ] No output `href` begins with `/` or ends with `/`; crawler test (Prompt 09) passes on the new fixture too.
- [ ] `tests/implemented_features.txt` contains `clean_links`; `ruff` + tests green; `md2site build docs --strict` clean.

## Out of scope
Math/admonitions/etc. (their manifest cases stay skipped). Performance work beyond item 4. Rewriting external URLs that point at the docs' own public site.

## Commit / handoff
`feat(links): clean, extensionless and .html link resolution` + `test: fixture manifests` → push → report (include the before/after `vuejs/docs` counts).
