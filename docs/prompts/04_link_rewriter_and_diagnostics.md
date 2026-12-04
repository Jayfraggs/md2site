# Prompt 04 — Link rewriter, wikilinks, source-file linking, diagnostics

**Goal:** the product's core promise — **every reference becomes a working URL or a precise, structured warning.** Implements PRD §6.3 and §6.4.
**Depends on:** 02, 03. **Can run in parallel with:** 05 (separate files). **Read first:** `AGENTS.md`, `PRD_v1.2.md` §4, §6.3, §6.4, §7 (link-related keys).
**Time box:** ~2 h. This is the highest-risk prompt; be thorough.

## Modules you own
`links.py`, `wikilinks.py`, `diagnostics.py`. (`assets.py` is Prompt 06; here you only *plan* asset copies.)

## Design (follow it)
```
resolve_site(site) -> None      # mutates page.tokens, fills site.assets, site.diagnostics
```
1. **Index first** (`build_index(site)`): maps for pages by posix rel path, by lowercase stem, by lowercase title, by alias; per page the set of heading ids (from Prompt 03). A file-existence helper that also does a **case-exact directory listing check** (to detect `MD2S006`).
2. **Then rewrite** each page's tokens. Walk **tokens**, never raw text with regex. Touch `link_open[href]`, `image[src]`, and the wikilink tokens below. Do not touch `code_inline`, `fence`, or `html_block` (except the opt-in inline-code feature).
3. **Pure core:** `classify(href) -> Kind` (`external | mailto_tel | anchor | absolute | relative | empty`) and `resolve_relative(page, href) -> Resolution` (a dataclass: kind `page | doc_asset | repo_file | broken`, target abs path, fragment, line spec) with **no I/O beyond an injected `exists()`** so it is unit-testable.

## Tasks
1. **`diagnostics.py`:** `Collector` (append, sorted output, counts), the code table from PRD §6.4 as constants, human formatter (`docs/a.md:12  MD2S001  Link target not found: …  → did you mean …`) and `to_json(summary) -> str` matching PRD schema exactly. `suggestion` via `difflib.get_close_matches` against known page paths / repo files (cutoff ~0.6).
2. **Wikilinks (`wikilinks.py`):** a markdown-it **inline rule** (registered before `link`) for `[[target]]`, `[[target#heading]]`, `[[target|label]]`, `[[target#heading|label]]` and embeds `![[file.png]]`. Emits normal `link_open/text/link_close` (or `image`) tokens carrying the raw target in `token.meta["wikilink"]` so the rewriter resolves them with the same machinery. Resolution order and tie-break exactly as PRD §6.3 → `MD2S003` (ambiguous, nearest wins) / `MD2S004` (unresolved: render as `<span class="broken-link" title="Unresolved wikilink">label</span>`). Wikilinks inside code are untouched automatically (inline rule never runs there).
3. **Markdown links to pages:** `.md`/`.markdown` targets (and directories containing an index/README) → relative `.html` URL via `paths.rel_url(from=page.out_rel, to=target.out_rel)`, fragment preserved and **validated** against the target's heading ids (`MD2S005`). Same-page `#anchor` validated too. **Never emit a URL ending in `/`** — always `…/index.html`.
4. **Doc assets** (non-Markdown file under `docs_dir`, e.g. images, JSON): record `AssetCopy(src, dest_rel)` mirroring the relative path; URL is the relative path between the page and that dest.
5. **Repo files outside `docs_dir`** (source code, configs): behaviour per `source_link_mode` (CLI `--mode` already merged into `config` by the caller):
   - `relative`: `os.path.relpath(target_abs, start=<abs dir of the generated html file>)` where the generated file lives at `output_dir/page.out_rel`. Convert to posix, percent-encode segments. Document in code that this works only while `_site/` stays inside the repo checkout.
   - `editor`: `{editor_scheme}://file/<abs path>` + `:line` if given. On Windows keep the drive (`vscode://file/C:/Users/me/x.py`). Percent-encode safely.
   - `remote`: `{remote_repo_url.rstrip('/')}/blob/{remote_branch}/<repo-relative posix path>` + `#L42` / `#L42-L50`. Empty URL → fall back to `relative` and emit `MD2S010` **once per build**, not per link.
   - `auto`: `href` = relative result, plus attribute `data-remote="<remote url>"` (same `MD2S010` fallback rule). Prompt 05 adds the tiny runtime script.
   - Line specs: accept `#L42`, `#L42-L50`, and `:42` suffix on the link target; strip them before the filesystem check.
   - Images outside `docs_dir` → `AssetCopy` to `_external/<repo-relative path>`; the image `src` points at the copy.
   - Target outside `repo_root` (e.g. `../../../etc/passwd`) → no link rewriting beyond leaving it as-is + `MD2S007`.
6. **External links:** `http(s)://` get `class="external"` and `rel="noopener"` (add to existing attrs, don't clobber). `mailto:`/`tel:` untouched.
7. **Broken references:** unresolved page/file/asset → `MD2S001`/`MD2S002`, with file + line (use the enclosing block token's `map[0] + 1`; note in a comment that inline line numbers are approximate), `target`, `suggestion`. Leave the original `href`, add `class="broken-link"` and `data-broken="true"` so it is visible in the output. Case mismatch → `MD2S006` but still resolve.
8. **Percent-encoding and odd names:** decode `%20`/unicode before touching disk; re-encode when emitting. Support links with spaces written as `<./my file.md>` (CommonMark angle form).
9. **Opt-in `autolink_code_paths`:** for `code_inline` tokens that are exactly a path (optionally with `:42`) which exists on disk under `repo_root`, convert into a link token pair using the same source-mode logic. Off by default. Never applies to fences.
10. **Collision/duplicates:** make sure two different sources can't map to the same `AssetCopy.dest_rel` silently (`MD2S008`).

## Tests — this prompt needs the most
- A **parametrized table of ≥ 40 cases** against `resolve_relative`/the rewriter with an in-memory `exists()`: sibling/parent/child `.md`; with/without fragment; directory with index vs README vs neither; wikilink variants (path, stem, title, alias, with heading, with label, ambiguous, unresolved, embed); doc asset; repo file in each mode (`relative`, `editor`, `remote`, `auto`, `remote` with empty URL); line suffix variants; image outside docs; target escaping `repo_root`; spaces, `%20`, unicode; case mismatch; same-page anchor good/bad; external/mailto/tel; link inside code span and fence (**must not change**); angle-bracket destinations; Windows-style drive path for editor mode.
- Diagnostics: JSON matches the schema, sorted deterministically, `suggestion` is populated for a near-miss typo.
- A tiny end-to-end test using the real filesystem (tmp_path): scan → parse → resolve, assert rewritten hrefs and the diagnostics list.

## Acceptance criteria
- [ ] Every row of the PRD §6.3 table is covered by at least one test.
- [ ] No output URL begins with `/` or ends with `/`; no `http` URL is generated except `remote` mode and `external` links.
- [ ] `--mode` override works through `config` (add a unit test that builds the same page in all four modes).
- [ ] Rewriting twice is idempotent (second run changes nothing, adds no duplicate diagnostics).
- [ ] `ruff` + tests green.

## Out of scope
HTML templates, JS (`data-remote` swapper), file copying to disk (plan only), CLI output.

## Commit / handoff
`feat(links): resolver, wikilinks, source modes, diagnostics` → push → report (list any PRD ambiguities you resolved).
