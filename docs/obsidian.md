---
title: Obsidian Vault Publishing
---

# Publishing an Obsidian Vault

Enable `"obsidian": true` in `md2site.config.json` to publish Obsidian vaults as deterministic, offline (`file://`) static websites while keeping all existing non-Obsidian sites untouched when disabled.

```json
{
  "obsidian": true,
  "wikilinks": true,
  "tags": true,
  "backlinks": true
}
```

## Supported Syntax

| Obsidian Feature | Support | Notes |
| --- | --- | --- |
| `[[Note]]`, `[[folder/Note]]`, `[[Note\|Alias]]` | ✅ Full | Shortest-path resolution; `MD2S003` warning on ambiguous filenames |
| `[[#Heading]]`, `[[Note#Heading]]`, `[[Note#H1#H2]]` | ✅ Full | Case-insensitive and nested heading chain resolution |
| `^blockid` & `[[Note#^blockid]]` | ✅ Full | Works on paragraphs, headings, lists, blockquotes, tables, code fences, and callouts |
| `![[Note]]`, `![[Note#Heading]]`, `![[Note#^blockid]]` | ✅ Full | Inlines rendered HTML inside `.transclusion`; bounded at depth 5 |
| `![[img.png\|300]]`, `![[img.png\|300x200]]` | ✅ Full | Emits `<img>` with `width`/`height` attributes |
| `![[clip.mp3]]`, `![[demo.mp4]]`, `![[doc.pdf]]` | ✅ Full | Emits `<audio controls>`, `<video controls>`, or document download link |
| `#tag`, `#nested/tag`, front-matter `tag` | ✅ Full | Builds `tags/*.html`, adds parent hierarchy tags, indexes in search |
| `%%inline%%` and multi-line comments | ✅ Full | Stripped before parsing and inside embeds; preserves line numbers |
| `> [!type]-` / `> [!type]+`, custom & nested callouts | ✅ Full | Rendered via accessible `<details>` / `<summary>` disclosures |
| `==highlight==`, footnotes `[^1]`, `- [x]` tasks, math, Mermaid | ✅ Full | Built-in offline support |
| `.canvas` files | ⚠️ Skipped | Not converted; emits one `MD2S016` `info` notice per vault |
| `dataview`, `dataviewjs`, `tasks`, `query` code blocks | ⚠️ Plain code | Not executed; rendered as plain code with `MD2S016` `info` |
| Third-party Obsidian plugin syntax | ❌ Unsupported | Rendered verbatim |

## Known Differences from Obsidian

1. **Query fences (`dataview`, `dataviewjs`, `tasks`, `query`):** `md2site` is strictly static and never executes dynamic queries at build or runtime. These blocks render as plain `<pre><code>` blocks and emit an `MD2S016` `info` diagnostic.
2. **Canvas (`.canvas`) files:** Not rendered into HTML and excluded from the built output, surfaced via a single `MD2S016` `info` diagnostic (`N .canvas file was not built`).
3. **Block ID HTML placement:** Stripped from visible prose and emitted as `id="^blockid"` on the target HTML block element (or `<tr>` for table rows). Embedded/transcluded clones strip duplicate `id="^..."` attributes so host pages preserve valid unique DOM IDs.
4. **Transclusion depth & cycles:** Recursive `![[...]]` expansion is capped at depth `5`. Cycles emit `MD2S017` warnings and degrade cleanly to plain links instead of looping.
5. **Inline `#tag` delimiters & hierarchy:** Inline tags require start-of-text, whitespace, or `(` immediately before `#` (never matching `#123` pure numbers, code spans, URLs, links, or raw HTML). Nested tags such as `#project/alpha` automatically propagate parent tags (`project`) onto the page, tag index pages (`tags/<slug>.html`), and search keywords.
6. **Unterminated comments:** A trailing `%%` with no matching closing `%%` emits an `MD2S016` `info` notice and leaves the remainder literal rather than discarding the rest of the file.

## Vault Tips

- Prefer explicit folder paths (`[[projects/alpha/notes]]`) when two folders share a filename; otherwise `md2site` warns with `MD2S003` and links the first sorted match.
- Keep attachments under a dedicated folder such as `attachments/` — `md2site` automatically copies referenced images, audio, video, and PDFs into `_site/` with relative URLs safe for `file://`.
- Exclude Obsidian app metadata in `md2site.config.json`:

```json
{
  "obsidian": true,
  "exclude": [".obsidian/**", ".trash/**", "Templates/**"]
}
```
