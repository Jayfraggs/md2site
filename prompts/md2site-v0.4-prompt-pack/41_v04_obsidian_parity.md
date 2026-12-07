# Prompt 41 — Obsidian vault parity (`obsidian: true`)

**Goal:** make md2site a good renderer for Obsidian vaults. PRD v1.2 started from `[[wikilinks]]`; v0.3 leaves the rest of the vault dialect unsupported: probe results on 0.3.0 — `![[Note]]` → `MD2S004`, `![[Note#^block]]`/`^block` → `MD2S005`, `%%comments%%` leak into pages, inline `#tags` are plain text, `> [!note]-` is not collapsible.
**Depends on:** 35 (include machinery/line map), 31–34. **Read first:** `AGENTS.md`, `00_V04_CONTEXT.md`, `PRD_v0.4_delta.md` §3 (`obsidian`), §5 (transclusion contract); `tests/fixtures/obsidian_vault`; `wikilinks.py`.
**Modules you own:** `wikilinks.py`, new `obsidian.py`, `includes.py` (shared extraction helpers), `markdown.py` (rules behind the flag), `tags.py`, `ext_blocks.py` (foldable callouts), `static/css/md2site.css`.
**Time box:** ~4 h. **Caveat:** the fixture is small and written from the documented syntax; Task 9 requires a realistic vault corpus so the feature is validated on something messier than a toy.

## Tasks (all behind `obsidian: true`; default off so nothing changes for existing sites)
1. **Transclusion:** `![[Note]]`, `![[Note#Heading]]` (heading to the next heading of the same or higher level), `![[Note#^blockid]]` (the block carrying that id), `![[Note|alias]]` (alias ignored). Contract: `<div class="transclusion" data-source="Note A.md" [data-target="Section"]>…</div>` with a visible "from Note A" link to the source. Content is parsed as Markdown **in the context of the source note** (relative links/images inside the embedded text must resolve relative to the *source* file — carry an `origin` on tokens/lines through the Prompt-35 offset map). Depth cap 5; **cycle detection** (`MD2S017` naming the chain; the cyclic embed renders as a plain link); each embed re-reads from the per-build cache. Missing note/heading/block → `MD2S017` (keep `MD2S004` for wikilinks, not embeds, under this flag).
2. **Media/attachments:** `![[img.png]]`, `![[img.png|300]]`, `![[img.png|300x200]]` (width/height via the Prompt-32 allowlist), `![[audio.mp3]]`/`.ogg`/`.wav` → `<audio controls>`, `![[clip.mp4]]`/`.webm` → `<video controls>`, `![[doc.pdf]]` → a link (+ `#page=N` honoured). Filename resolution: exact vault-relative path, else **unique filename anywhere in the vault** (shortest path wins; ambiguity → `MD2S003` listing candidates). Copy referenced files as doc assets.
3. **Block ids:** a trailing `^blockid` (letters, digits, `-`) at the end of a paragraph, list item, heading, quote or table row is removed from the visible text and the element gets `id="^blockid"` (registered in the anchor index; duplicate → `MD2S013`). `[[Note#^blockid]]` links resolve and are validated; `[[#Heading]]` and `[[#^id]]` refer to the current page; nested heading paths `[[Note#H1#H2]]` resolve to the deepest.
4. **Inline tags:** `#tag`, `#nested/tag`, `#tag-with-dash` (not purely numeric, not inside code/links/HTML/URLs/heading markers, must be preceded by start/space/`(`) → `<a class="tag" href="…tags/<slug>.html">#nested/tag</a>`; the page's tags gain the full tag **and** its parents (`project/alpha` ⇒ `project/alpha`, `project`). Slug rule as the existing tag pages (nested `/` → `-`). Front-matter `tags`, `tag` and `aliases` also honoured.
5. **Comments:** `%%…%%` (inline and multi-line) removed before parsing, never inside code; unterminated `%%` → `MD2S016` info and left literal.
6. **Foldable callouts:** `> [!type]- Title` (collapsed) and `> [!type]+ Title` (open) become `<details>` per the callout contract (PRD v0.3 §5; `data-callout` keeps the original type); `> [!type] Title` without fold marks stays a normal callout with a custom title; unknown types map via the existing table; nested callouts work.
7. **Other dialect bits:** `==highlight==` (v0.3), footnotes, task lists, `$math$` unchanged; `.canvas`, Dataview/Tasks queries (` ```dataview `/` ```tasks `) → `MD2S016` info and rendered as plain code; Obsidian-style `[[Note]]` to an alias defined in front matter works (v0.3); embeds of search/query blocks unsupported (info).
8. **Graph/search/backlinks integration:** transclusions count as links for the graph and backlinks (type `embed`), tags feed tag pages and search; transcluded text is **not** indexed twice (index each note once).
9. **Realistic vault corpus:** create `tests/fixtures/vault_realistic/` with ≥ 30 notes written to resemble a real vault (daily notes, project notes with nested tags, meeting notes with callouts and tasks, attachments in a folder, duplicate filenames in different folders, aliases, a canvas file, a Dataview block, a block-reference chain, a 3-note embed cycle, embeds with spaces/Unicode, headings with punctuation). Build it with `obsidian: true`; the expected diagnostics list is part of the fixture manifest (`expected.json`, same format) — review every diagnostic by hand.
10. **Docs:** `docs/obsidian.md` (supported syntax table with ✅/⚠️/❌, vault tips, differences from Obsidian), `docs/configuration.md`, `docs/adopting.md` (vault recipe), `CHANGELOG.md`.

## Tests
- Manifest `obsidian_vault` passes → register `obsidian`; plus the realistic-vault manifest.
- Unit: heading-extent extraction (levels, setext headings, headings inside fences), block-id attachment rules per element type, tag recognition matrix (numeric-only, in URL, in heading, in code, with punctuation, Unicode tags, emoji), comment edge cases (adjacent, nested-looking, inside tables), fold marks, embed alias/size parsing, filename resolution ties, relative links inside embedded text from a different directory, cycle chains (self, A↔B, ring of 1,000), depth bomb, missing targets.
- **Hostile/linearity:** register all new scanners in `test_redos.py` (`![[` ×100k, `%%` ×500k, `#`+letters runs ×1M, `^` pumps, `[!x]-` ×100k); stress rows `vault_embed_ring_1000`, `vault_embed_fanout_5000`; Hypothesis strategies gain vault fragments; escaping property for aliases/tags/note names with quotes and `<`.
- **Real-world:** none public is pinned yet — if you can identify a permissively licensed public vault (e.g. a documented example vault) add it to `corpora.toml` with its SHA and baseline; otherwise state clearly in the report that validation rests on the realistic fixture.

## Acceptance criteria
- [ ] `obsidian_vault` and `vault_realistic` manifests pass; `obsidian` registered.
- [ ] With `obsidian: false`, output for every existing fixture is **byte-identical** to before.
- [ ] No embed can read outside the vault/repo root; cycles never hang (tests prove it).
- [ ] The report lists every Obsidian behaviour that is knowingly different from Obsidian.
- [ ] `ruff` + tests + stress quick + browser green; `md2site build docs --strict` clean.

## Out of scope
Obsidian plugins, Canvas rendering, Dataview execution, live preview, sync, wikilink autocompletion.

## Commit / handoff
`feat(obsidian): transclusion and block ids`, `feat(obsidian): tags, comments, foldable callouts`, `test(obsidian): realistic vault` → push → report (known differences, diagnostics review).
