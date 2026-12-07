# Prompt 31 — Link, scheme and anchor hardening (+ four new real-world corpora)

**Goal:** fix the verified link bugs so warnings mean real problems and **nothing links to the wrong page silently**: URI schemes, query-only links, files in excluded directories, raw-HTML/footnote anchors. Also install the v0.4 fixtures and widen the real-world corpus.
**Depends on:** 30. **Read first:** `AGENTS.md`, `00_V04_CONTEXT.md`, `PRD_v0.4_delta.md` §1, §6 (row 31), §9.2; `findings/V03_VERIFICATION.md` §3–4 (B1–B4).
**Modules you own:** `links.py`, `paths.py`, `scanner.py` (exclusion-aware existence only), `markdown.py` (anchor collection from raw HTML), `tests/test_fixture_manifests.py`, `tests/implemented_features.txt`, `tests/stress/corpora.toml`.
**Time box:** ~3 h.

## Tasks
1. **Install the v0.4 fixtures.** Copy `fixtures/*` (eight folders) from this pack into `tests/fixtures/` verbatim. Extend `tests/test_fixture_manifests.py` with the two additions in `fixtures/README.md` (`nav_order` case type; `diagnostics.absent`; `.mdx` → `.html`), mirroring `fixtures/run_manifest.py` exactly. Prove the *starting baseline* matches the numbers in `fixtures/README.md` before changing product code (paste it in the report).
2. **B1 — URI schemes.** Any href matching RFC 3986 `^[A-Za-z][A-Za-z0-9+.-]*:` is **external**, *except* a Windows drive path (`^[A-Za-z]:[\\/]`). External means: untouched href, no local resolution, no `MD2S001/002`. `http(s)` keep `class="external"` + `rel="noopener"`; other schemes get `data-scheme="irc"` only. Dangerous schemes (`javascript:`, `data:`, `vbscript:`) stay neutralized as in v0.3. Hand-written scheme scan (linear; cap scheme length at 64).
3. **B2 — query-only and fragment-only forms.** `?q=x`, `?q=x#frag`, `#frag`, `` (empty) refer to the **current page** (keep query/fragment; output `./page.html?q=x`). `/?q=x` refers to the docs-root index. Never fall through to "directory index". Add a regression test for each form on index **and** non-index pages, and a Hypothesis property: for any href beginning with `?` or `#`, the output target path equals the source page's output path.
4. **B3 — excluded directories.** Existence checks must fall back to the real filesystem for paths inside excluded directories (`.github/`, `.vscode/`, `node_modules/`, user `exclude` globs). Such files are **repo-file links** (use `source_link_mode`; never copied into the output; never enumerated during the scan — performance). Case-mismatch (`MD2S006`) and escaping `repo_root` (`MD2S007`) rules still apply.
5. **B4 — anchor index completeness.** Valid fragment targets are: heading ids (incl. explicit ids), footnote ids (`fn1`, `fnref1`…), `id=`/`name=` attributes on **any** raw-HTML element (`<a id>`, `<a name>`, `<h2 id>`, `<span id>`, `<div id>` in `html_block` and `html_inline` tokens), and ids added by attribute lists (Prompt 32 will register them via the same API — design `AnchorIndex.add(page, id, source)` now). Parse raw HTML with a bounded, linear scanner (or `html.parser` with size caps); handle quotes, unquoted values, entities, case-insensitive attribute names; ignore code spans/fences. Anchors stay case-sensitive. Record the anchor's origin so `MD2S005` messages can say "ids found on that page: …" (closest match as `suggestion`).
6. **Diagnostics accuracy:** the message "directory has no index page" may only be emitted for targets that really are directories. Review every message for truthfulness.
7. **Widen the real-world ratchet.** Add to `tests/stress/corpora.toml`, pinned (SHAs in `findings/V03_VERIFICATION.md §3`): `rust-lang/book` (`src`), `facebook/docusaurus` (`website/docs`), `jekyll/jekyll` (`docs/_docs`), `0xAX/linux-insides` (`.`). **Record the baselines first, with v0.3 behaviour,** commit them, then fix, then ratchet down. Add a `[corpus.<name>.config]` block for settings you recommend per corpus (empty for now; Prompts 33/35/36 fill them). Record per corpus: pages, warnings per code, `syntax_leak` buckets (extend the oracle: `{{#`, `{%`, `{{<`, `import ` at line start in `.md`/`.mdx`, `<Tabs`, `{ .`/`{ #`/`{: `), and skipped-file counts by extension.
8. **Diagnostics for skipped files (silent-behaviour rule):** when the scan skips files with extensions that look like docs (`.mdx` while `mdx` is not yet supported, `.rst`, `.adoc`, `.txt`) emit one **warning-level** `MD2S016`-style notice **per extension** ("N `.mdx` files were not built") until Prompt 35 handles `.mdx`; `.rst`/`.adoc` stay documented non-goals but are still counted in the notice. Use the existing warning level now; Prompt 34 migrates it to `info`.
9. **Docs:** `docs/link-resolution.md` (schemes, query-only forms, excluded dirs, anchor sources table), `CHANGELOG.md`.

## Tests
- Manifest `link_edge_cases`: all cases pass (`link_schemes`, `query_only_links`, `link_hidden_dirs`, `html_anchors`, `link_edge_cases`) — register them.
- Unit table (≥ 40 rows): every scheme family incl. uppercase `HTTP:`, `a:b`, `C:\x`, `c:/x`, `mailto:`, `tel:`, `javascript:`, `data:`, `irc://`, `ftp://`, `git+ssh://`, `view-source:`, `chrome://`, trailing `:`; query/fragment-only forms; hidden-dir files (exists, missing, case mismatch, symlink out of repo); raw-HTML id variants (single/double/unquoted, uppercase tag, `<A NAME=x>`, ids inside comments/CDATA/code must **not** count, duplicate ids).
- **Linearity:** register the scheme scanner and HTML-id scanner in `test_redos.py` (`a`×1M with no `:`, `<a id="` ×200k unclosed, `<` pumps, 1 MB attribute values); add adversarial rows; extend Hypothesis `hrefs()`/`markdown_text()` with schemes and raw-HTML ids (property 3: no emitted `href` that begins with `/`, ends with `/`, or contains `\`; schemes preserved byte-for-byte).
- Crawler/principle scan on the new fixtures passes.
- **Real-world:** re-run `-m realworld --update-baseline` and show the diff. Expected: `jekyll` `irc://` warning gone; `linux-insides` `.github` warning gone; `mkdocs-material` `?q=` (5 × `MD2S001`) gone; `docusaurus` now reports the skipped-`.mdx` notice; counts only decrease.

## Acceptance criteria
- [ ] Starting baseline reproduced, then all five link-hardening features pass and are registered.
- [ ] No input in the unit table or Hypothesis run links to a different page than the one written (property 3 extended).
- [ ] New corpora baselines committed *before* fixes; ratchet diff only decreases.
- [ ] Skipped `.mdx`/`.rst`/`.adoc` files are counted in one notice per extension; no silent skip remains (grep the scanner for `continue` paths and justify each in the report).
- [ ] `ruff` + tests + stress quick + browser green; `md2site build docs --strict` clean.

## Out of scope
`url_prefix`/permalink aliases (33), attribute-list anchors (32), `.mdx` support (35).

## Commit / handoff
`test: v0.4 fixtures and manifest runner`, `test(realworld): add four corpora baselines`, `fix(links): uri schemes, query-only links, excluded dirs`, `fix(anchors): raw html and footnote ids` → push (via `git commit -F`) → report (baseline, ratchet diff, scanner skip audit).
