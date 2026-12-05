# Prompt 16 — v0.2: Exact inline link line numbers in diagnostics

**Goal:** report the exact 1-based source line number for every inline link, image, wikilink, embed, and autolinked code-path diagnostic — even inside multi-line paragraphs, list items, blockquotes/callouts, and documents with front matter.
**Depends on:** 13. **Read first:** `AGENTS.md`, `docs/PRD.md` §6.4, `src/md2site/links.py`, `src/md2site/markdown.py`, `src/md2site/frontmatter.py`, `tests/test_links_and_diagnostics.py`.
**Time box:** ~1 h.

## Modules you own
`src/md2site/markdown.py`, `src/md2site/links.py`, `src/md2site/wikilinks.py`, `tests/test_links_and_diagnostics.py`, `CHANGELOG.md` (note removal of limitation in Prompt 18).

## Context
In v0.1.0, `resolve_site` in `src/md2site/links.py` sets `line = (token.map[0] + 1)` from the enclosing block `inline` token. In a 6-line paragraph where a broken link appears on line 5 of that paragraph, the diagnostic currently points to line 1 of the paragraph. Agents consuming `md2site check --json` and humans scanning terminal output benefit from exact line numbers.

## Design (follow it)
1. **How `markdown-it-py` structures inline tokens:**
   - Each `inline` block token has `token.map = [start_line_0based, end_line_0based]` (already offset-adjusted if front matter is stripped — verify how `parse()` in `src/md2site/markdown.py` handles front matter lines!).
   - Inside `inline.children`:
     - `softbreak` and `hardbreak` tokens advance the source line by `1`.
     - Multi-line `code_inline`, `html_inline`, or `text` tokens (if any contain `\n`) advance the line by `child.content.count("\n")`.
     - Multi-line link labels (`[foo\nbar](./broken.md)`) and reference-style links (`[foo][ref]` where `[ref]` is defined elsewhere or inline `[foo](\n./broken.md)`) should be tested explicitly:
       - Track `current_line` as you walk `inline.children`: start at `block_start_line`, record `child_line = current_line` for each link/image/wikilink/code_inline diagnostic, and increment `current_line` on `softbreak` (`+1`), `hardbreak` (`+1`), and embedded `\n` in token content.
       - Also verify front-matter offset: if `parse()` strips YAML front matter before calling `engine.parse(body)` (or uses `front_matter_plugin`), confirm `token.map[0] + 1` matches the **actual 1-based line number in the `.md` file on disk** (including `---` front matter lines and CRLF line endings)! If front matter currently shifts `token.map`, fix that offset in `markdown.py` too!
   - Watch out for `_alerts_core_rule`: when `> [!NOTE]\n> [broken](./x.md)` strips the first `[!NOTE]` line from the callout's paragraph, ensure `inline_tok.map[0]` is bumped by `+1` when the leading `[!KIND]` + `softbreak` was removed, so diagnostics inside GitHub alerts report the exact line!
2. **Deterministic & zero-regex-on-raw-source:**
   - Keep line tracking purely token-driven (no fragile re-scanning of raw Markdown with regex).
   - Keep `resolve_site` idempotent (rewriting twice produces identical lines and zero duplicate diagnostics).

## Tasks
1. Verify how `parse()` in `src/md2site/markdown.py` preserves 1-based file line numbers when YAML front matter is present and when `_alerts_core_rule` strips `[!NOTE]` lines; adjust `token.map` if shifted.
2. Update the inline child walk in `src/md2site/links.py` (`resolve_site`) to maintain exact `current_line` per child token and pass it to every `collector.add(...)` call (`MD2S001`–`MD2S007`, `MD2S010`).
3. Remove the "approximate line numbers" comment in `src/md2site/links.py`.
4. Verify existing tests (including `tests/fixtures/site_broken` and `tests/test_links_and_diagnostics.py`) and add thorough exact-line tests.

## Tests
Add to `tests/test_links_and_diagnostics.py`:
- Multi-line paragraph with broken `.md` link (`MD2S001`), broken asset (`MD2S002`), broken wikilink (`MD2S004`), and broken anchor (`MD2S005`) on lines 3, 4, 5, 6 → exact lines `3, 4, 5, 6`.
- Document with 5-line YAML front matter (`---\ntitle: X\norder: 1\ntags: [a]\n---\n\nParagraph\n[bad](./nope.md)\n`) → exact line `8`.
- Multi-line list items (`- ok\n  [bad](./nope.md)\n- next\n  [[Missing]]`) → exact lines for each item.
- Broken link inside a GitHub callout (`> [!WARNING]\n> Line 1\n> [bad](./nope.md)`) → exact line `3`.
- Broken link inside a GFM table (header line 1, separator line 2, row 1 line 3, row 2 line 4) → exact row line `4`.
- CRLF (`\r\n`) file with front matter + multi-line paragraph → exact lines match LF file.

## Acceptance criteria
- [ ] Every inline diagnostic reports the exact 1-based line number of the offending link/image/wikilink/code-path in the source `.md` file.
- [ ] Front matter and GitHub callouts do not skew line numbers.
- [ ] Existing `site_broken` fixture diagnostics and `tests/test_site_crawl.py` pass (update any fixture expectation only if the old line number was approximate, and note why in the report).
- [ ] `ruff check .`, `ruff format --check .`, and `pytest -q` pass.

## Out of scope
Column numbers (`col`), adding new diagnostic codes, reference-link definition line lookup beyond the usage site.

## Commit / handoff
`feat(diagnostics): report exact inline line numbers for link diagnostics` → push → report.
