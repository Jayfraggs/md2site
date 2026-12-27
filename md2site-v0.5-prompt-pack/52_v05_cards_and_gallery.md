# Prompt 52 — Cards and galleries

**Goal:** the writeup's landing page groups artifacts into categories with counts and a card per item. Provide the Markdown-native equivalents: a hand-written **`cards`** list and an auto-generated **`gallery`** over pages and artifacts, grouped by tag/folder/status.
**Depends on:** 45, 51 (artifact pages), 37 (pagination component, if shipped). **Read first:** `AGENTS.md`, `00_V05_CONTEXT.md`, `PRD_v0.5_delta.md` §3 (`gallery`), §5 (cards, gallery); fixtures `components_basic` (`cards`) and `html_artifacts` (`gallery`); `tags.py`, `graph.py`, `nav.py`.
**Modules you own:** new `ext_gallery.py`, `ext_components.py` (cards transform), `components.py` entries, `graph.py` (gallery edges), `static/css`, `search.py` (index only the host page text).
**Time box:** ~2.5 h.

## Tasks
1. **`::: cards [cols=N]`.** Expects one bullet list; each item whose first inline is a link → `<a class="card" href="…"><span class="card-title">…</span><span class="card-desc">…</span></a>` inside `<div class="cards" data-columns="N">` (N from `cols=`, default = auto → `data-columns` omitted and CSS `auto-fit`). The link target goes through the normal resolver (pages, clean links, aliases, artifacts, external). Remaining text of the item is the description (inline Markdown allowed except links, which are flattened to text because an `<a>` cannot nest); a first image in the item becomes `<img class="card-thumb" loading="lazy" alt="">`. Items without a leading link render as a non-link `<div class="card">` (a card without a destination is legitimate and raises no diagnostic); only a container with no list is misuse (`MD2S025`).
2. **`::: gallery from=DIR [group=tag|folder|status|none] [sort=title|date|order|path] [limit=N] [cols=N]`.** Params follow the container title line; unknown params ⇒ `MD2S025` warning naming them. Collect pages under `DIR` (docs-root-relative, recursive): Markdown pages, `.mdx` pages and **artifact pages**, excluding the gallery page itself, `hidden`, `draft`, synthetic indexes, redirect stubs, and tag pages. Card content = title, description (front-matter/`<meta>`; fall back to the first paragraph, ≤ 160 chars), up to 3 tag chips, optional status badge (PRD §5 colours), optional date. Optional thumbnail from `md2site:thumbnail`/front-matter `thumbnail` (copied asset) — COULD.
3. **Grouping.** `group=tag` (default from `gallery.default_group`): one `<section class="gallery-group" id="SLUG">` per tag with `<h2 …>TAG <span class="gallery-count">N</span></h2>`; a page with several tags appears in each group; untagged pages go to "Other" (last). Groups sorted alphabetically (case-insensitive, stable); `group-sort=count` (SHOULD) sorts by size then name. `group=folder` uses the first path segment under `DIR`; `group=status` uses `status` (unknown ⇒ "Other"); `group=none` renders a single `cards` grid without headings. A `<nav class="gallery-nav" aria-label="Groups">` at the top lists `<a href="#SLUG">TAG <span>N</span></a>` pills (omit for ≤ 1 group). Ids are slugs unique per page (suffix on collisions, tag name with Unicode handled by the heading slugger). Item sort within a group: `order` → title (default) / date desc / path.
4. **Behaviours.** Empty result ⇒ a visible "No pages found in DIR" paragraph (`class="gallery-empty"`) and `MD2S025` warning (likely a typo in `from=`). `from=` escaping the docs root ⇒ `MD2S007`. More than 500 cards: render the first 500 and a pagination link (reuse the Prompt-37 component if present; else cap + `info`). The gallery page's links count as **inbound links** in the Prompt-28 graph (so listed pages are not orphans) and as backlinks only when `backlinks_from_galleries: true` (default false — documented).
5. **CSS.** `cards`/`gallery` share one responsive grid (`repeat(auto-fit, minmax(16rem, 1fr))`, honouring `data-columns` as a max); whole-card link target with visible focus ring (`:focus-visible` on the `<a class="card">`), hover without layout shift, long titles wrap, descriptions clamp to 3 lines (`-webkit-line-clamp` with a non-clamped fallback); `forced-colors`, print (cards become a list-like block with the URL printed for external links), RTL-safe.
6. **Search:** the gallery page indexes its heading names and card titles only (card descriptions are indexed on their own pages) — avoid duplicate-result noise.
7. **Umbrella:** after all of 45–52 pass, register `components` (the `components-umbrella` case: the only diagnostic in `components_basic` is the seeded `MD2S025`).
8. **Docs:** `docs/markdown-extensions.md` (cards), `docs/galleries.md` (gallery parameters, grouping rules, an "artifact index" recipe mirroring the writeup's landing page, tag hygiene tips for agents), `docs/components.md` (generated), `CHANGELOG.md`.

## Tests
- Manifests `components_basic` (`cards`, umbrella `components`) and `html_artifacts` (`gallery`) pass → register `cards`, `gallery`, `components`.
- Unit: param parser (quotes, unknown/duplicate params, bad `cols`), grouping matrix (multi-tag, no tag, tags differing only by case/Unicode normalisation → merged with first spelling shown, tags that slug identically → suffix), sort modes with ties, exclusions (hidden/draft/synthetic/stub/self), `limit`, 500-card cap, escaping of titles/descriptions/tags, artifacts + md + mdx mixed, `from=` normalisation (`./artifacts/`, trailing slash, backslashes), deterministic ordering across filesystems.
- **Zero cost:** pages without the containers byte-identical.
- **Linearity/stress:** `gallery_5000_pages` (grouping is O(n log n); ≤ calibrated budget with ≥ 20 % headroom), a page with 1,000 galleries? (cap: ≤ 20 galleries per page, extras plain text + `info`); Hypothesis: every card in a gallery links to an existing output file (the crawler property), group counts equal card counts, no page appears twice in one group.
- **Browser:** keyboard traversal of cards, focus ring visible, jump pills navigate to groups, 375 px layout without horizontal scroll, axe clean in both themes on the artifact-index page.

## Acceptance criteria
- [ ] `cards`, `gallery`, `components` features pass and are registered; umbrella case green.
- [ ] A gallery over the realistic artifact corpus (Prompt 51) renders ≥ 10 cards in tag groups with correct counts (screenshot described in the report).
- [ ] No colour-only meaning; axe zero serious/critical; CSS total still ≤ 14 KB growth cap (report the running total).
- [ ] `ruff` + tests + stress quick + browser green; `md2site build docs --strict` clean.

## Out of scope
Auto-generated thumbnails/screenshots, client-side filtering/search within a gallery, drag-to-rearrange, masonry layouts, RSS of galleries.

## Commit / handoff
`feat(components): cards`, `feat(gallery): generated galleries` → push → report (artifact-gallery description, umbrella evidence, CSS total).
