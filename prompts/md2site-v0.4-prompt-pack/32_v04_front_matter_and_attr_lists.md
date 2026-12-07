# Prompt 32 — Richer front matter (YAML subset, TOML, optional PyYAML) and attribute lists

**Goal:** parse front matter the way people actually write it (all 13 mkdocs-material front-matter warnings come from `description: >`), and support attribute lists (`{ #id .class key=val }`), which mkdocs-material uses on 87 lines in 25 files.
**Depends on:** 31 (anchor API). **Read first:** `AGENTS.md`, `00_V04_CONTEXT.md`, `PRD_v0.4_delta.md` §3 (`frontmatter`, `attr_lists`, `attr_allowlist`), §5 (attribute-list contract); `findings/V03_VERIFICATION.md` (B6, B7); `src/md2site/frontmatter.py`.
**Modules you own:** `frontmatter.py`, new `attrs.py`, `markdown.py` (attr-list core rule; merge with custom-id handling from v0.3), `config.py` (new keys), `pyproject.toml` (`yaml` extra), `static/css` (none expected).
**Time box:** ~3.5 h.

## Part A — front matter
1. **YAML subset, still dependency-free, linear, bounded** (`max_front_matter_bytes` stays):
   - comments: full-line and trailing ` # …` (not inside quotes);
   - block scalars `|` and `>` with chomping (`-`, `+`) and indentation indicators; folded `>` joins lines with a space and keeps blank-line paragraph breaks; literal `|` keeps newlines;
   - multi-line plain scalars (indented continuation lines), multi-line double-quoted scalars (line folding; escapes `\n \t \" \\ \uXXXX`) and single-quoted (`''`);
   - block lists of scalars **and** of maps; nested block maps of any depth (stored as dict/list — pages can read them); flow collections `[ … ]` / `{ … }` **spanning lines**;
   - scalar typing: ints, floats, booleans (`true/false` only — not `yes/no`), `null`/`~`, ISO dates → **ISO strings** (determinism);
   - unsupported constructs (anchors `&x`, aliases `*x`, tags `!!x`, merge `<<`, complex keys `? `) → `MD2S009` with the exact line and a specific message — never silent, never a crash. Duplicate keys → `MD2S009` (last wins).
   - Tabs used for indentation → `MD2S009` (matches the fixture's one intentionally invalid file).
2. **TOML front matter** with `+++ … +++` via stdlib `tomllib`; same field mapping; TOML errors → `MD2S009`.
3. **`frontmatter.parser`: `"builtin"` (default) | `"auto"`** — `auto` uses `yaml.safe_load` when PyYAML is importable (optional extra `md2site-cli[yaml]`; **not** a runtime dependency), falling back to builtin. Normalise PyYAML output to the builtin types (dates → ISO strings, keys → str). Write a **differential test**: ≥ 60 front-matter samples (including every construct above and the real mkdocs-material/jekyll/docusaurus files) must produce identical dicts under both parsers except for the documented unsupported constructs.
4. **Field mapping:** `title`, `description`, `tags` (string or list; split comma-separated strings), `date`/`updated` (ISO strings), `order`, `draft`, `hidden`, `aliases`, `lang`, `image`, `noindex`, `edit`, `search`, `llms` keep working; unknown keys are preserved in `page.meta` and never break rendering.
5. **Fixture `frontmatter`:** all YAML cases pass (`folded`, `literal`, `crlf`, `comments`, block/flow lists → tag pages, nested maps, multi-line quoted) and the TOML cases; the **only** remaining diagnostic is `invalid.md` (exact).

## Part B — attribute lists
6. **Grammar (PRD §5 contract):** `{ … }` or `{: … }` with tokens `#id`, `.class`, `key=value`, `key="…"`, `key='…'`, bare `key`. Valid only if **every** token parses; otherwise the braces stay literal (`Plain text with { braces } stays.`). Attach rules: after an ATX/setext heading, directly after an inline link or image, at the end of a paragraph or list item, or alone on the line **after** a block (paragraph, list item, blockquote, fence, table). Heading `{#id}` from v0.3 becomes a special case of this parser (explicit-id reservation order, `MD2S013` duplicates, anchor registration via the Prompt-31 `AnchorIndex` all unchanged).
7. **Safety:** attributes are set only if they pass `attr_allowlist` (default: `id class title lang dir width height loading decoding align target rel` plus `data-*` and `aria-*`). **Never** allow `style`, `on*`, `srcdoc`, `href`, `src`, `formaction`, `action`. `target="_blank"` forces `rel="noopener"` (merge, don't overwrite). Classes are normalised (`[A-Za-z0-9_-]+`), ids validated (`[A-Za-z0-9_:.-]+`), values HTML-escaped. Dropped attributes emit `MD2S021` (use `warning` until Prompt 34 introduces `info`). `align=left|right|center` becomes a class (`md-align-left`) rather than an attribute.
8. **Where it applies:** headings (id/class), paragraphs, list items, links (`.md-button`, `target`), images (`width`, `height`, `loading`, `align`), blockquotes, tables (class only), fences (class only). Hand-written scanner; no regex with nested quantifiers; cap attribute-list length (2 KB).
9. **Search/TOC/text extraction** never include attribute-list text; heading ids and TOC use explicit ids.
10. **Docs:** `docs/markdown-extensions.md` (attribute lists with examples + allowlist table + safety rationale), `docs/frontmatter.md` (supported YAML subset table, TOML, parser modes, `MD2S009` messages), `docs/configuration.md`, `CHANGELOG.md`.

## Tests
- Manifests `frontmatter` and `attr_lists` pass → register `frontmatter_yaml`, `frontmatter_toml`, `attr_lists`.
- Unit tests: every YAML construct (including chomping/indent indicator matrix), CRLF/BOM, Unicode, empty values, `key:` with only a comment, keys with colons in quotes, very long lines, 5 MB bodies; attr-list attach rules (each element type), invalid token sequences, nested braces, escaped braces, adjacent to math/footnotes/emoji, inside tables and blockquotes, collision with `{#id}`.
- **Security tests:** a corpus of ≥ 40 hostile attribute lists (`onclick`, `style`, `href=javascript:`, `src=x onerror`, quotes/angle brackets in values, `data-` with newlines, Unicode escapes, very long values) → output has no executable attribute; Hypothesis escaping property extended to attr values.
- **Linearity:** register the YAML scanner and attr-list scanner in `test_redos.py` (`>` + 5 MB block scalar, `[`×500k multi-line flow, `{ .a` ×100k unclosed, `{{{{`×1M, quotes pumps); add adversarial rows; Hypothesis strategies gain front-matter variants and attr lists.
- **Real-world:** re-run `-m realworld --update-baseline`; expected: `mkdocs-material` `MD2S009` 13 → 0, attr-list leaks → 0, jekyll/docusaurus/rust-book front-matter diagnostics → 0 (anything left must be explained).

## Acceptance criteria
- [ ] `frontmatter` + `attr_lists` manifests fully pass; features registered.
- [ ] Differential test (builtin vs PyYAML) green; PyYAML is **not** a runtime dependency (verify `pip show` requires).
- [ ] `mkdocs-material` front-matter warnings = 0 and attr-list leak count = 0 (ratchet diff in report).
- [ ] Security corpus yields zero executable attributes; escaping property green.
- [ ] Linearity + stress quick + browser + `ruff` green; docs build `--strict`.

## Out of scope
Full YAML (anchors/aliases/tags), JSON front matter, attribute lists on arbitrary inline spans (`[text]{.cls}`), Kramdown block IAL on separate lines for every block type beyond those listed.

## Commit / handoff
`feat(frontmatter): block scalars, comments, nested, flow, toml`, `feat(frontmatter): optional pyyaml parser`, `feat(markdown): attribute lists with allowlist` → push → report (differential test results, security corpus summary, ratchet diff).
